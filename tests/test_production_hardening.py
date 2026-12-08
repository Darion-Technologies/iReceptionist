from __future__ import annotations

import base64
import hashlib
import hmac
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ireceptionist.api.app import _validate_production_settings, create_app, get_storage
from ireceptionist.api.auth_routes import get_auth_storage
from ireceptionist.api.billing_routes import get_billing_storage
from ireceptionist.api.telephony import verify_exotel_signature
from ireceptionist.integrations import CallStorage
from ireceptionist.integrations.auth_storage import AuthStorage
from ireceptionist.integrations.billing_storage import BillingStorage
from ireceptionist.settings import AppSettings, get_settings


def _setup_app(
    tmp_path: Path,
    *,
    auth_mode: str = "open",
    plivo_auth_token: str = "",
    exotel_api_token: str = "",
    rate_limit: int = 12,
    livekit: bool = False,
):
    configs_dir = tmp_path / "clients"
    configs_dir.mkdir(exist_ok=True)
    shutil.copy(
        Path("configs/clients/darion_demo_realty.yaml"),
        configs_dir / "darion_demo_realty.yaml",
    )
    db_file = tmp_path / "hardening.db"
    call_store = CallStorage(sqlite_path=str(db_file))
    auth_store = AuthStorage(sqlite_path=str(db_file))
    billing_store = BillingStorage(sqlite_path=str(db_file))
    cfg = AppSettings(
        app_env="test",
        auth_mode=auth_mode,
        auth_session_secret="test-production-secret-key",
        bootstrap_superadmin_email="super@darion.example",
        bootstrap_superadmin_password="SuperPassword123!",
        active_client_id="darion_demo_realty",
        client_configs_dir=configs_dir,
        livekit_sip_trunk_uri="sip:darion@sip.livekit.cloud",
        livekit_url="wss://example.livekit.cloud" if livekit else "",
        livekit_api_key="APITESTKEY" if livekit else "",
        livekit_api_secret="APITESTSECRET_32_BYTES_MINIMUM_OK!" if livekit else "",
        plivo_auth_token=plivo_auth_token,
        exotel_api_token=exotel_api_token,
        demo_token_rate_limit_per_min=rate_limit,
        database_url="",
        sqlite_db_path=db_file,
    )
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: cfg
    app.dependency_overrides[get_storage] = lambda: call_store
    app.dependency_overrides[get_auth_storage] = lambda: auth_store
    app.dependency_overrides[get_billing_storage] = lambda: billing_store
    return app, call_store, auth_store, billing_store


def test_webhook_signatures_and_demo_rate_limit(tmp_path: Path) -> None:
    app, _, auth, _ = _setup_app(
        tmp_path,
        auth_mode="enforced",
        plivo_auth_token="plivo-secret-123",
        exotel_api_token="exotel-secret-456",
        rate_limit=2,
        livekit=True,
    )
    client = TestClient(app)

    # Forged / missing Plivo signature rejected in enforced mode
    bad_plivo = client.post(
        "/telephony/plivo/inbound",
        data={"From": "+919900112233", "To": "+914012345678", "CallUUID": "u1"},
    )
    assert bad_plivo.status_code == 401

    nonce = "nonce-999"
    req_url = "http://testserver/telephony/plivo/inbound?source=controlled"
    signed_callback = f"{req_url}.CallUUIDu1DirectioninboundFrom+919900112233To+914012345678.{nonce}"
    sig = base64.b64encode(
        hmac.new(b"plivo-secret-123", signed_callback.encode(), hashlib.sha256).digest()
    ).decode("ascii")
    ok_plivo = client.post(
        "/telephony/plivo/inbound?source=controlled",
        headers={"X-Plivo-Signature-V3": sig, "X-Plivo-Signature-V3-Nonce": nonce},
        data={"From": "+919900112233", "To": "+914012345678", "CallUUID": "u1", "Direction": "inbound"},
    )
    assert ok_plivo.status_code == 200
    assert "<User>sip:darion@sip.livekit.cloud</User>" in ok_plivo.text

    # Forged Exotel rejected, valid Exotel accepted
    bad_exo = client.post(
        "/telephony/exotel/inbound",
        params={"From": "+919900112233", "To": "+914012345678", "CallSid": "s1"},
    )
    assert bad_exo.status_code == 401
    ok_exo = client.post(
        "/telephony/exotel/inbound",
        params={
            "From": "+919900112233",
            "To": "+914012345678",
            "CallSid": "s1",
            "token": "exotel-secret-456",
        },
    )
    assert ok_exo.status_code == 200

    # /api/v1/demo/token rate limit: 2 allowed, 3rd returns 429
    assert client.post("/api/v1/demo/token", json={"client_id": "darion_demo_realty"}).status_code == 401
    operator = auth.create_user(
        email="operator@example.test", password="ControlledFixture42!", full_name="Operator",
        global_role="superadmin",
    )
    session, _ = auth.create_session(user_id=operator.id)
    client.headers["Authorization"] = f"Bearer {session}"
    r1 = client.post("/api/v1/demo/token", json={"client_id": "darion_demo_realty"})
    r2 = client.post("/api/v1/demo/token", json={"client_id": "darion_demo_realty"})
    r3 = client.post("/api/v1/demo/token", json={"client_id": "darion_demo_realty"})
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r3.status_code == 429
    assert "Retry-After" in r3.headers


def test_visit_manage_token_and_password_reset(tmp_path: Path) -> None:
    app, _, auth_store, _ = _setup_app(tmp_path, auth_mode="enforced")
    client = TestClient(app)

    # Create public booking -> returns manage_token
    bk_res = client.post(
        "/api/v1/bookings",
        json={
            "client_id": "darion_demo_realty",
            "project_name": "Darion Meadows",
            "prospect_name": "Ananya Rao",
            "prospect_phone": "+919876546454",
            "scheduled_start": "2026-12-20T11:00:00",
        },
    )
    assert bk_res.status_code == 201
    bk_id = bk_res.json()["id"]
    manage_token = bk_res.json()["manage_token"]
    assert manage_token.startswith("v2.")
    assert client.get(f"/api/v1/bookings/{bk_id}?token={manage_token}tamper").status_code == 401

    # Anonymous management requires the issued credential.
    assert client.get(f"/api/v1/bookings/{bk_id}").status_code == 401
    assert client.get(f"/api/v1/bookings/{bk_id}?phone_last4=0000").status_code == 401

    assert client.get(f"/api/v1/bookings/{bk_id}?token={manage_token}").status_code == 200
    assert (
        client.patch(
            f"/api/v1/bookings/{bk_id}?token={manage_token}",
            json={"confirmation_status": "cancelled"},
        ).status_code
        == 200
    )

    # Protected list endpoint rejects anonymous when enforced
    assert client.get("/api/v1/calls?client_id=darion_demo_realty").status_code == 401

    # Password reset flow (non-enumerating + revokes prior session)
    user = auth_store.create_user(
        email="owner@darion.example",
        password="OldPassword123!",
        full_name="Owner User",
    )
    old_session, _ = auth_store.create_session(user_id=user.id)
    assert auth_store.get_session_context(old_session) is not None

    # Unknown email returns generic 200 (no enumeration)
    unknown_forgot = client.post("/api/v1/auth/forgot-password", json={"email": "nobody@none.example"})
    assert unknown_forgot.status_code == 200

    issued = auth_store.create_password_reset_token("owner@darion.example", ttl_minutes=30)
    assert issued is not None
    raw_reset, _ = issued
    reset_res = client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_reset, "new_password": "NewPassword456!"},
    )
    assert reset_res.status_code == 200
    # Old session revoked and token cannot be replayed
    assert auth_store.get_session_context(old_session) is None
    assert (
        client.post(
            "/api/v1/auth/reset-password",
            json={"token": raw_reset, "new_password": "AnotherPassword789!"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": "owner@darion.example", "password": "NewPassword456!"},
        ).status_code
        == 200
    )


def test_pdf_invoice_dunning_sweep_and_dpdp_erasure(tmp_path: Path) -> None:
    app, call_store, _, billing_store = _setup_app(tmp_path, auth_mode="open")
    client = TestClient(app)

    # Issue invoice & verify binary PDF output
    inv = billing_store.create_invoice(
        client_id="darion_demo_realty",
        subtotal_inr=12999.0,
        status="issued",
    )
    pdf_res = client.get(f"/api/v1/invoices/{inv.id}/receipt?format=pdf")
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content.startswith(b"%PDF-1.4")
    assert inv.invoice_number.encode("ascii") in pdf_res.content

    # Push usage over 80% on Starter (400 mins -> 330 mins) & verify dunning Day 14 pause
    billing_store.update_subscription("darion_demo_realty", plan_code="starter")
    call_res = client.post(
        "/api/v1/clients/darion_demo_realty/usage/record-call",
        json={"call_session_id": "call-quota-80", "duration_seconds": 330 * 60},
    )
    assert call_res.status_code == 201
    assert "quota_80" in call_res.json()["alerts_emitted"]

    # Day 15 sweep transitions subscription to paused -> inbound failover = True
    future_ref = (datetime.now(UTC) + timedelta(days=15)).isoformat()
    sweep_res = client.post(
        "/api/v1/admin/billing/run-sweep",
        json={"reference_now_iso": future_ref},
    )
    assert sweep_res.status_code == 200
    assert any(d["stage"] == "dunning_d14" for d in sweep_res.json()["dunning_actions"])
    assert billing_store.should_failover_inbound("darion_demo_realty") is True

    # Seed caller PII & test DPDP export + erasure
    call = call_store.create_call_session(
        client_id="darion_demo_realty",
        room_name="dpdp-room-1",
        caller_number="+919988776655",
        called_did="+914012345678",
    )
    call_store.append_transcript(
        call_session_id=call.id,
        speaker="caller",
        content="My name is Vikram, call +919988776655",
    )
    call_store.save_lead(
        client_id="darion_demo_realty",
        caller_name="Vikram",
        caller_phone="+919988776655",
        budget_min_inr=5000000,
        budget_max_inr=9000000,
        preferred_locations=["Kokapet"],
        asset_category="villa",
        acquisition_timeline="1-3 months",
        qualification_status="qualified",
        call_session_id=call.id,
    )

    exp_res = client.get("/api/v1/clients/darion_demo_realty/dpdp/export?phone=%2B919988776655")
    assert exp_res.status_code == 200
    assert len(exp_res.json()["calls"]) == 1
    assert len(exp_res.json()["leads"]) == 1

    erase_res = client.post(
        "/api/v1/clients/darion_demo_realty/dpdp/erase",
        json={"phone": "+919988776655"},
    )
    assert erase_res.status_code == 200
    assert erase_res.json()["calls_anonymized"] == 1
    assert erase_res.json()["leads_anonymized"] == 1
    assert erase_res.json()["transcripts_redacted"] == 1
    assert call_store.get_transcript(call.id)[0].content == "[Redacted per DPDP request]"


def test_fail_closed_webhooks_production_guard_and_rate_limits(tmp_path: Path) -> None:
    # verify_exotel_signature fails closed when api_token is missing
    assert verify_exotel_signature(payload_str="x", api_token="") is False

    # Production startup guard blocks missing AUTH_MODE=enforced / secret / DATABASE_URL
    with pytest.raises(RuntimeError, match="Production startup blocked"):
        _validate_production_settings(
            AppSettings(app_env="production", auth_mode="open", database_url="")
        )

    app, _, auth, _ = _setup_app(
        tmp_path,
        auth_mode="enforced",
        plivo_auth_token="",
        exotel_api_token="",
        rate_limit=1,
        livekit=True,
    )
    client = TestClient(app)

    # Enforced mode refuses unsigned webhooks when secrets are unset (503)
    assert client.post("/telephony/plivo/inbound").status_code == 503
    assert client.post("/telephony/exotel/inbound").status_code == 503
    assert client.post("/api/v1/billing/webhooks/razorpay", content=b"{}").status_code == 503

    # Spoofing X-Forwarded-For does NOT bypass rate limit when trust_proxy_headers=False
    operator = auth.create_user(
        email="operator@example.test", password="ControlledFixture42!", full_name="Operator",
        global_role="superadmin",
    )
    session, _ = auth.create_session(user_id=operator.id)
    client.headers["Authorization"] = f"Bearer {session}"
    r1 = client.post(
        "/api/v1/demo/token",
        headers={"X-Forwarded-For": "1.1.1.1"},
        json={"client_id": "darion_demo_realty"},
    )
    r2 = client.post(
        "/api/v1/demo/token",
        headers={"X-Forwarded-For": "2.2.2.2"},
        json={"client_id": "darion_demo_realty"},
    )
    assert r1.status_code == 200
    assert r2.status_code == 429
