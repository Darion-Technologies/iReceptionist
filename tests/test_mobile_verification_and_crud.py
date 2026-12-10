"""Tests for mandatory mobile OTP verification, tenant/CRUD edit+delete tools, and PG 010 migration."""

from __future__ import annotations

import os
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from ireceptionist.api.app import create_app, get_storage
from ireceptionist.api.auth_routes import get_auth_storage
from ireceptionist.api.deps import get_knowledge_storage
from ireceptionist.integrations.auth_storage import AuthStorage
from ireceptionist.settings import AppSettings, get_settings


def _crud_settings(tmp_path: Path, *, app_env: str = "test") -> AppSettings:
    configs_dir = tmp_path / "clients"
    if not configs_dir.exists():
        shutil.copytree("configs/clients", configs_dir)
    return AppSettings(
        _env_file=None,
        app_env=app_env,
        auth_mode="enforced",
        auth_session_secret="mobile-otp-crud-secret-at-least-32chars!",
        client_configs_dir=configs_dir,
        bootstrap_superadmin_email="sa@irecep.test",
        bootstrap_superadmin_password="SuperPassword123!",
        database_url="",
    )


def test_mandatory_mobile_verification_and_full_crud_delete(tmp_path: Path) -> None:
    get_storage.cache_clear()
    get_auth_storage.cache_clear()
    get_knowledge_storage.cache_clear()
    settings = _crud_settings(tmp_path)
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    client = TestClient(app)

    # 1. Signup rejects invalid / missing phone number
    bad_phone = client.post(
        "/api/v1/auth/signup",
        json={
            "full_name": "Bad Phone",
            "email": "badphone@example.in",
            "phone": "123",
            "password": "StrongPassword!1",
            "agency_name": "Bad Phone Agency",
            "vertical": "real_estate",
            "city": "Hyderabad",
        },
    )
    assert bad_phone.status_code == 422

    # 2. Valid signup mandates mobile OTP before workspace / onboarding access
    signup = client.post(
        "/api/v1/auth/signup",
        json={
            "full_name": "Meera Reddy",
            "email": "meera@skyhomes.in",
            "phone": "9848011223",
            "password": "StrongPassword!1",
            "agency_name": "SkyHomes Realty",
            "vertical": "real_estate",
            "city": "Hyderabad",
        },
    )
    assert signup.status_code == 201
    s_json = signup.json()
    cid = s_json["client_id"]
    assert s_json["requires_mobile_verification"] is True
    assert s_json["user"]["phone"] == "+919848011223"
    assert s_json["user"]["phone_verified"] is False
    otp = s_json["dev_otp_preview"]
    assert len(otp) == 6

    # Accessing dashboard or onboarding before OTP verify returns 403
    assert client.get(f"/api/v1/clients/{cid}/dashboard").status_code == 403
    assert (
        client.post(
            f"/api/v1/clients/{cid}/onboarding/complete",
            json={
                "agency_name": "SkyHomes Realty",
                "city": "Hyderabad",
                "failover_agent_name": "Meera Reddy",
            },
        ).status_code
        == 403
    )

    # Wrong OTP fails
    bad_otp = client.post("/api/v1/auth/mobile/verify-otp", json={"otp": "000000"})
    assert bad_otp.status_code == 400

    # Valid OTP unlocks workspace & marks phone_verified=True
    good_otp = client.post("/api/v1/auth/mobile/verify-otp", json={"otp": otp})
    assert good_otp.status_code == 200
    assert good_otp.json()["verified"] is True
    assert good_otp.json()["user"]["phone_verified"] is True
    assert client.get(f"/api/v1/clients/{cid}/dashboard").status_code == 200

    # In production mode, dry_run preview OTP is never exposed in send-otp response
    existing_auth_store = get_auth_storage(settings)
    prod_settings = settings.model_copy(
        update={"app_env": "production", "database_url": "postgresql://u:p@127.0.0.1:5432/db"}
    )
    app.dependency_overrides[get_settings] = lambda: prod_settings
    app.dependency_overrides[get_auth_storage] = lambda: existing_auth_store
    prod_otp = client.post("/api/v1/auth/mobile/send-otp", json={"phone": "+919848099999"})
    assert prod_otp.status_code == 200
    assert "dev_otp_preview" not in prod_otp.json()
    app.dependency_overrides.pop(get_auth_storage, None)
    app.dependency_overrides[get_settings] = lambda: settings

    # 3. Full CRUD Modify + Delete across Bookings, Leads, Calls, Knowledge, Branches, Depts, Members
    store = app.dependency_overrides.get(get_storage, get_storage)(settings)
    call = store.create_call_session(
        client_id=cid, room_name="room-crud-1", caller_number="+919900112233", called_did="+914000000001"
    )
    lead = store.save_lead(
        client_id=cid,
        call_session_id=call.id,
        caller_name="Kiran Kumar",
        caller_phone="+919900112233",
        budget_min_inr=5_000_000,
        budget_max_inr=8_000_000,
        preferred_locations=["Kokapet"],
        asset_category="open_plots",
        acquisition_timeline="Immediate",
        qualification_status="nurture",
        qualification_notes="Initial inquiry",
    )
    slot_dt = (datetime.now(UTC) + timedelta(days=3)).replace(hour=11, minute=0, second=0, microsecond=0)
    bk = store.reserve_booking(
        client_id=cid,
        call_session_id=call.id,
        lead_id=lead.id,
        project_name="SkyHomes Phase 1",
        scheduled_start=slot_dt,
        scheduled_end=slot_dt + timedelta(minutes=45),
    )

    # Edit lead & booking
    lead_upd = client.patch(
        f"/api/v1/leads/{lead.id}",
        json={
            "caller_name": "Kiran Rao",
            "budget_max_inr": 9_500_000,
            "qualification_status": "qualified",
            "qualification_notes": "Confirmed site visit",
        },
    )
    assert lead_upd.status_code == 200
    assert lead_upd.json()["caller_name"] == "Kiran Rao"
    assert lead_upd.json()["qualification_status"] == "qualified"

    bk_upd = client.patch(
        f"/api/v1/bookings/{bk.id}",
        json={"project_name": "SkyHomes Phase 2", "confirmation_status": "completed"},
    )
    assert bk_upd.status_code == 200
    assert bk_upd.json()["project_name"] == "SkyHomes Phase 2"
    assert bk_upd.json()["confirmation_status"] == "completed"

    # Knowledge create -> edit -> delete
    kb_add = client.post(
        f"/api/v1/clients/{cid}/knowledge/documents",
        json={"title": "RERA Info", "source_type": "policy", "content_text": "All plots carry HMDA & RERA registration."},
    )
    assert kb_add.status_code == 201
    doc_id = kb_add.json()["document"]["id"]
    kb_edit = client.patch(
        f"/api/v1/clients/{cid}/knowledge/documents/{doc_id}",
        json={"title": "Updated RERA & Title Info"},
    )
    assert kb_edit.status_code == 200
    assert kb_edit.json()["title"] == "Updated RERA & Title Info"
    assert client.delete(f"/api/v1/clients/{cid}/knowledge/documents/{doc_id}").status_code == 200

    # Branch & Department create -> delete
    br = client.post(f"/api/v1/clients/{cid}/branches", json={"name": "Jubilee HQ", "city": "Hyderabad"})
    assert br.status_code == 201
    dp = client.post(f"/api/v1/clients/{cid}/departments", json={"name": "Sales Desk", "branch_id": br.json()["id"]})
    assert dp.status_code == 201
    assert client.delete(f"/api/v1/clients/{cid}/departments/{dp.json()['id']}").status_code == 200
    assert client.delete(f"/api/v1/clients/{cid}/branches/{br.json()['id']}").status_code == 200

    # Delete booking, lead, call
    assert client.delete(f"/api/v1/bookings/{bk.id}").status_code == 200
    assert client.delete(f"/api/v1/leads/{lead.id}").status_code == 200
    assert client.delete(f"/api/v1/calls/{call.id}").status_code == 200

    # Superadmin deletes tenant workspace cleanly
    sa = TestClient(app)
    sa_login = sa.post(
        "/api/v1/auth/login",
        json={"email": "sa@irecep.test", "password": "SuperPassword123!"},
    )
    assert sa_login.status_code == 200
    assert sa.delete(f"/api/v1/clients/{cid}").status_code == 200
    assert sa.get(f"/api/v1/clients/{cid}/config").status_code == 404


def test_live_postgres_010_mobile_otp_roundtrip() -> None:
    dsn = os.environ.get("DATABASE_URL", "").strip()
    if not dsn:
        env_p = Path(".env")
        if env_p.is_file():
            for line in env_p.read_text(encoding="utf-8").splitlines():
                if line.startswith("DATABASE_URL="):
                    dsn = line.split("=", 1)[1].strip().strip('"').strip("'")
                    break
    if not dsn.startswith(("postgresql://", "postgres://")):
        pytest.skip("DATABASE_URL not configured.")

    auth = AuthStorage(database_url=dsn)
    email = f"otp_{uuid4().hex[:8]}@darion.example"
    uid = ""
    try:
        user = auth.create_user(email=email, password="OtpPassword!1", full_name="OTP Test", phone="+919848000001")
        uid = user.id
        assert user.phone_verified_at is None
        otp = auth.create_mobile_otp(uid, "+919848000001")
        assert auth.verify_mobile_otp(uid, "999999") is None
        verified = auth.verify_mobile_otp(uid, otp)
        assert verified is not None
        assert verified.phone_verified_at is not None
    finally:
        if uid:
            with psycopg.connect(dsn) as conn, conn.cursor() as cur:
                cur.execute("DELETE FROM users WHERE id = %s::uuid", (uid,))
                conn.commit()


@pytest.mark.asyncio
async def test_send_otp_falls_back_to_twilio_whatsapp_when_sms_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    from ireceptionist.integrations.messaging import MessagingDispatcher

    calls: list[tuple[str, str, str]] = []

    async def _fake_send_twilio(self, *, to_number: str, from_number: str, body: str) -> bool:
        calls.append((to_number, from_number, body))
        return True

    monkeypatch.setattr(MessagingDispatcher, "_send_twilio", _fake_send_twilio)
    dispatcher = MessagingDispatcher(
        provider="twilio",
        twilio_account_sid="AC123",
        twilio_auth_token="tok123",
        twilio_whatsapp_from="+14155238886",
        twilio_sms_from="",
    )
    ok = await dispatcher.send_otp(to_phone="+919848011223", otp="654321")
    assert ok is True
    assert len(calls) == 1
    assert calls[0][0] == "whatsapp:+919848011223"
    assert calls[0][1] == "whatsapp:+14155238886"
    assert "654321" in calls[0][2]


@pytest.mark.asyncio
async def test_send_otp_with_plivo_sms_and_otp_provider_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ireceptionist.integrations.messaging import MessagingDispatcher
    from ireceptionist.release_gates import evaluate_release_gates

    plivo_calls: list[tuple[str, str, str]] = []

    async def _fake_send_plivo(self, *, to_number: str, from_number: str, body: str) -> bool:
        plivo_calls.append((to_number, from_number, body))
        return True

    monkeypatch.setattr(MessagingDispatcher, "_send_plivo_sms", _fake_send_plivo)

    # 1. Direct Plivo dispatcher uses plivo_sms_from
    dispatcher = MessagingDispatcher(
        provider="plivo",
        plivo_auth_id="MA_TEST",
        plivo_auth_token="tok_test",
        plivo_sms_from="+14155550100",
    )
    ok = await dispatcher.send_otp(to_phone="+919848011223", otp="123456")
    assert ok is True
    assert len(plivo_calls) == 1
    assert plivo_calls[0][0] == "+919848011223"
    assert plivo_calls[0][1] == "+14155550100"
    assert "123456" in plivo_calls[0][2]

    # 2. otp_provider="plivo" overrides messaging_provider="twilio" and falls back to plivo_did_number
    shutil.copytree("configs/clients", tmp_path / "clients")
    get_auth_storage.cache_clear()
    settings = AppSettings(
        _env_file=None,
        app_env="test",
        auth_mode="enforced",
        auth_session_secret="plivo-otp-test-secret-at-least-32chars!",
        client_configs_dir=tmp_path / "clients",
        messaging_provider="twilio",
        otp_provider="plivo",
        plivo_auth_id="MA_TEST",
        plivo_auth_token="tok_test",
        plivo_did_number="+918031178575",
        database_url="",
    )
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    client = TestClient(app)
    signup = client.post(
        "/api/v1/auth/signup",
        json={
            "full_name": "Plivo Owner",
            "email": "plivo_owner@darion.example",
            "phone": "+919848077889",
            "password": "StrongPassword!1",
            "agency_name": "Plivo Realty",
            "vertical": "real_estate",
            "city": "Hyderabad",
        },
    )
    assert signup.status_code == 201
    assert signup.json()["otp_sent"] is True
    assert "dev_otp_preview" not in signup.json()
    assert len(plivo_calls) == 2
    assert plivo_calls[1][0] == "+919848077889"
    assert plivo_calls[1][1] == "+918031178575"

    # 3. Failing Plivo dispatch surfaces diagnostic error instead of silent success
    async def _fail_plivo(self, *, to_number: str, from_number: str, body: str) -> bool:
        self.last_error = "plivo HTTP 400: Invalid source"
        return False

    monkeypatch.setattr(MessagingDispatcher, "_send_plivo_sms", _fail_plivo)
    resend = client.post("/api/v1/auth/mobile/send-otp", json={"phone": "+919848077889"})
    assert resend.status_code == 200
    assert resend.json()["sent"] is False
    assert resend.json()["provider"] == "plivo"
    assert "plivo HTTP 400" in resend.json()["error"]

    # 4. Release gates accept plivo as a live messaging provider
    gate_report = evaluate_release_gates(
        AppSettings(
            _env_file=None,
            app_env="production",
            auth_mode="enforced",
            messaging_provider="plivo",
            plivo_auth_id="MA_TEST",
            plivo_auth_token="tok_test",
            plivo_sms_from="+14155550100",
            database_url="",
        )
    )
    assert gate_report["gates"]["C"]["checks"]["live_messaging_configured"] is True
    app.dependency_overrides.clear()
