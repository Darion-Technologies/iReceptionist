"""P0 security, tenant isolation, booking concurrency, billing, and qualification regression tests."""

from __future__ import annotations

import hashlib
import hmac
import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from ireceptionist.agent.tools import evaluate_qualification
from ireceptionist.api.app import _validate_production_settings, create_app, get_storage
from ireceptionist.api.auth_routes import (
    create_visit_manage_token,
    get_auth_storage,
    verify_visit_manage_token,
)
from ireceptionist.api.billing_routes import get_billing_storage
from ireceptionist.config import (
    ClientConfig,
    DuplicateDIDError,
    UnknownDIDError,
    load_client_config,
    resolve_client_by_did,
    save_client_config,
)
from ireceptionist.integrations import BookingConflictError, CallStorage
from ireceptionist.integrations.auth_storage import AuthStorage
from ireceptionist.integrations.billing_storage import BillingStorage
from ireceptionist.settings import AppSettings, get_settings


def test_did_fail_closed_and_duplicate_rejection(tmp_path: Path) -> None:
    configs_dir = tmp_path / "clients"
    configs_dir.mkdir()
    base = load_client_config("darion_demo_realty", Path("configs/clients"))
    base_with_did = base.model_copy(
        update={"integrations": base.integrations.model_copy(update={"telephony_did": "+914011112222"})}
    )
    save_client_config(base_with_did, configs_dir)

    with pytest.raises(UnknownDIDError):
        resolve_client_by_did("+914099998888", configs_dir, "darion_demo_realty", allow_fallback=False)

    with pytest.raises(UnknownDIDError):
        resolve_client_by_did("", configs_dir, "darion_demo_realty", allow_fallback=False)

    # Duplicate DID in another client config causes DuplicateDIDError
    dup_cfg = ClientConfig.model_validate(
        {
            "client_id": "dup_realty",
            "agency": {
                "name": "Dup Realty",
                "city": "Hyderabad",
                "failover_agent_name": "RM",
                "failover_agent_phone": "+919900001122",
            },
            "integrations": {"telephony_did": "4011112222"},
        }
    )
    save_client_config(dup_cfg, configs_dir)
    with pytest.raises(DuplicateDIDError):
        resolve_client_by_did("+914011112222", configs_dir, "darion_demo_realty", allow_fallback=False)


def test_api_rejects_duplicate_did_and_unknown_did_in_production(tmp_path: Path) -> None:
    configs_dir = tmp_path / "clients"
    configs_dir.mkdir()
    base = load_client_config("darion_demo_realty", Path("configs/clients"))
    save_client_config(
        base.model_copy(
            update={"integrations": base.integrations.model_copy(update={"telephony_did": "+914011112222"})}
        ),
        configs_dir,
    )
    db_file = tmp_path / "p0.db"
    prod_cfg = AppSettings(
        _env_file=None,
        app_env="production",
        auth_mode="enforced",
        auth_session_secret="super-strong-production-secret-32chars!",
        database_url="",
        sqlite_db_path=db_file,
        client_configs_dir=configs_dir,
        livekit_sip_trunk_uri="sip:darion@sip.livekit.cloud",
        exotel_api_token="exo-token-prod",
        bootstrap_superadmin_email="sa@darion.example",
        bootstrap_superadmin_password="SuperPassword123!",
    )
    get_storage.cache_clear()
    get_auth_storage.cache_clear()
    get_billing_storage.cache_clear()
    call_store = CallStorage(sqlite_path=str(db_file))
    auth_store = AuthStorage(sqlite_path=str(db_file))
    billing_store = BillingStorage(sqlite_path=str(db_file))
    auth_store.ensure_bootstrap_superadmin("sa@darion.example", "SuperPassword123!")

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: prod_cfg
    app.dependency_overrides[get_storage] = lambda: call_store
    app.dependency_overrides[get_auth_storage] = lambda: auth_store
    app.dependency_overrides[get_billing_storage] = lambda: billing_store
    client = TestClient(app)

    # Unknown DID fails closed in production (404, not routed to default tenant)
    unknown_exo = client.post(
        "/telephony/exotel/inbound",
        params={
            "From": "+919900112233",
            "To": "+914099990000",
            "CallSid": "exo-unknown-1",
            "token": "exo-token-prod",
        },
    )
    assert unknown_exo.status_code == 404

    # Superadmin creating a second tenant with duplicate DID gets 409 (HTTPS required for Secure prod cookie)
    sa = TestClient(app, base_url="https://testserver")
    assert (
        sa.post(
            "/api/v1/auth/login",
            json={"email": "sa@darion.example", "password": "SuperPassword123!"},
        ).status_code
        == 200
    )
    dup_res = sa.post(
        "/api/v1/clients",
        json={
            "client_id": "second_realty",
            "agency": {
                "name": "Second Realty",
                "city": "Hyderabad",
                "failover_agent_name": "Lead RM",
                "failover_agent_phone": "+919800000001",
            },
            "integrations": {"telephony_did": "+914011112222"},
        },
    )
    assert dup_res.status_code == 409

    # Production booking without live Google Calendar exposes reconciliation_required, NOT fake confirmed
    bk = client.post(
        "/api/v1/bookings",
        json={
            "client_id": "darion_demo_realty",
            "project_name": "Darion Meadows",
            "prospect_name": "Aarav",
            "prospect_phone": "+919876543210",
            "scheduled_start": "2026-12-28T10:00:00",
        },
    )
    assert bk.status_code == 201
    assert bk.json()["confirmation_status"] == "reconciliation_required"
    assert bk.json()["calendar_event_id"] == ""


def test_atomic_booking_conflict_and_incomplete_lead_qualification(tmp_path: Path) -> None:
    cfg = load_client_config("darion_demo_realty", Path("configs/clients"))

    # Incomplete qualification must NOT be marked qualified
    status_empty, reason_empty = evaluate_qualification(
        config=cfg,
        budget_max_inr=None,
        preferred_locations=[],
        acquisition_timeline="",
    )
    assert status_empty == "nurture"
    assert "incomplete" in reason_empty.lower()

    status_no_budget, _ = evaluate_qualification(
        config=cfg,
        budget_max_inr=None,
        preferred_locations=["Mokila"],
        acquisition_timeline="immediate_0_3_months",
    )
    assert status_no_budget == "nurture"

    # Atomic SQLite booking reservation rejects overlapping concurrent attempts
    storage = CallStorage(sqlite_path=str(tmp_path / "atomic.db"))
    tz = ZoneInfo("Asia/Kolkata")
    start = datetime(2026, 12, 29, 10, 0, tzinfo=tz)
    end = start + timedelta(minutes=45)
    b1 = storage.reserve_booking(
        client_id="darion_demo_realty",
        project_name="Darion Meadows",
        scheduled_start=start,
        scheduled_end=end,
    )
    assert b1.confirmation_status == "synchronization_pending"
    with pytest.raises(BookingConflictError):
        storage.reserve_booking(
            client_id="darion_demo_realty",
            project_name="Darion Meadows",
            scheduled_start=start + timedelta(minutes=15),
            scheduled_end=end + timedelta(minutes=15),
        )


def test_rbac_authoritative_call_duration_and_webhook_dedup(tmp_path: Path) -> None:
    configs_dir = tmp_path / "clients"
    configs_dir.mkdir()
    shutil.copy(
        Path("configs/clients/darion_demo_realty.yaml"),
        configs_dir / "darion_demo_realty.yaml",
    )
    db_file = tmp_path / "rbac_billing.db"
    get_storage.cache_clear()
    get_auth_storage.cache_clear()
    get_billing_storage.cache_clear()
    call_store = CallStorage(sqlite_path=str(db_file))
    auth_store = AuthStorage(sqlite_path=str(db_file))
    billing_store = BillingStorage(sqlite_path=str(db_file))

    rzp_secret = "rzp_wh_secret_12345"
    cfg = AppSettings(
        _env_file=None,
        app_env="test",
        auth_mode="enforced",
        auth_session_secret="test-secret-with-at-least-32-characters",
        client_configs_dir=configs_dir,
        database_url="",
        sqlite_db_path=db_file,
        razorpay_webhook_secret=rzp_secret,
    )
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: cfg
    app.dependency_overrides[get_storage] = lambda: call_store
    app.dependency_overrides[get_auth_storage] = lambda: auth_store
    app.dependency_overrides[get_billing_storage] = lambda: billing_store

    viewer_user = auth_store.create_user(
        email="viewer@darion.example",
        password="ViewerPass#2026",
        full_name="Viewer User",
        phone="+919800000010",
        phone_verified=True,
    )
    auth_store.upsert_membership(user_id=viewer_user.id, client_id="darion_demo_realty", role="viewer")

    owner_user = auth_store.create_user(
        email="owner@darion.example",
        password="OwnerPass#2026",
        full_name="Owner User",
        phone="+919800000011",
        phone_verified=True,
    )
    auth_store.upsert_membership(user_id=owner_user.id, client_id="darion_demo_realty", role="client_owner")

    viewer = TestClient(app)
    viewer.post("/api/v1/auth/login", json={"email": "viewer@darion.example", "password": "ViewerPass#2026"})

    # Viewer cannot mutate config, calendar-sync, OAuth disconnect, or record usage
    assert viewer.put(
        "/api/v1/clients/darion_demo_realty/calendar-sync",
        json={"google_calendar_id": "primary"},
    ).status_code == 403
    assert viewer.post("/api/v1/clients/darion_demo_realty/google-oauth/disconnect").status_code == 403
    assert viewer.post(
        "/api/v1/clients/darion_demo_realty/usage/record-call",
        json={"call_session_id": "forged", "duration_seconds": 60},
    ).status_code == 403
    assert viewer.get("/api/v1/calls/non-existent-session/transcript").status_code == 404

    # Server-authoritative call duration overrides client-supplied duration_seconds
    owner = TestClient(app)
    owner.post("/api/v1/auth/login", json={"email": "owner@darion.example", "password": "OwnerPass#2026"})
    sess = call_store.create_call_session(
        client_id="darion_demo_realty",
        room_name="auth-call-1",
        caller_number="+919900112233",
    )
    call_store.complete_call_session(sess.id)  # ~1s real session
    rec_res = owner.post(
        "/api/v1/clients/darion_demo_realty/usage/record-call",
        json={"call_session_id": sess.id, "duration_seconds": 99999},
    )
    assert rec_res.status_code == 201
    assert rec_res.json()["authoritative_seconds"] < 10
    assert rec_res.json()["summary"]["usage"]["voice_minutes_used"] == 1

    # Cross-tenant session ID is rejected with 403
    other_sess = call_store.create_call_session(
        client_id="other_tenant",
        room_name="other-room-1",
    )
    assert owner.post(
        "/api/v1/clients/darion_demo_realty/usage/record-call",
        json={"call_session_id": other_sess.id, "duration_seconds": 60},
    ).status_code == 403

    # Razorpay webhook replay deduplication
    from datetime import datetime
    from decimal import Decimal

    billing_store.attach_razorpay_subscription(
        client_id="darion_demo_realty", customer_id="cust_1", subscription_id="sub_1",
    )
    issued = billing_store.create_invoice(client_id="darion_demo_realty", subtotal_inr=4999)
    wh_body = json.dumps(
        {
            "event": "subscription.charged",
            "created_at": 1770000000,
            "payload": {
                "subscription": {"entity": {
                    "id": "sub_1",
                    "current_start": int(datetime.fromisoformat(issued.period_start + "T00:00:00+00:00").timestamp()),
                    "current_end": int(datetime.fromisoformat(issued.period_end + "T00:00:00+00:00").timestamp()),
                }},
                "payment": {"entity": {
                    "id": "pay_unique_1",
                    "amount": int(Decimal(str(issued.total_inr)) * 100),
                    "status": "captured",
                    "currency": "INR",
                }},
            },
        }
    ).encode("utf-8")
    sig = hmac.new(rzp_secret.encode("utf-8"), wh_body, hashlib.sha256).hexdigest()
    first = TestClient(app).post(
        "/api/v1/billing/webhooks/razorpay",
        content=wh_body,
        headers={"X-Razorpay-Signature": sig, "X-Razorpay-Event-Id": "evt_1"},
    )
    second = TestClient(app).post(
        "/api/v1/billing/webhooks/razorpay",
        content=wh_body,
        headers={"X-Razorpay-Signature": sig, "X-Razorpay-Event-Id": "evt_1"},
    )
    assert first.status_code == 200 and first.json().get("duplicate") is not True
    assert second.status_code == 200 and second.json().get("duplicate") is True
    assert len(billing_store.list_invoices("darion_demo_realty")) == 1
    assert billing_store.get_invoice(issued.id).status == "paid"


def test_visit_manage_token_expiry_and_production_secret_length() -> None:
    s = AppSettings(_env_file=None, auth_session_secret="long-enough-secret-key-for-testing")
    tok = create_visit_manage_token("bk-123", s, ttl_seconds=60)
    assert verify_visit_manage_token("bk-123", tok, s) is True
    assert verify_visit_manage_token("bk-other", tok, s) is False

    parts = tok.split(".")
    expired_tok = f"v2.1.{parts[2]}"
    assert verify_visit_manage_token("bk-123", expired_tok, s) is False

    with pytest.raises(RuntimeError, match="AUTH_SESSION_SECRET"):
        _validate_production_settings(
            AppSettings(
                _env_file=None,
                app_env="production",
                auth_mode="enforced",
                auth_session_secret="too-short",
                database_url="postgresql://user:pass@localhost:5432/db",
            )
        )
