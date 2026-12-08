"""Tests for Step 5 usage metering, idempotent ledger, quota alerts, and RBAC."""

from __future__ import annotations

import shutil
from pathlib import Path

from fastapi.testclient import TestClient

from ireceptionist.api.app import create_app
from ireceptionist.api.auth_routes import get_auth_storage
from ireceptionist.api.billing_routes import get_billing_storage
from ireceptionist.settings import AppSettings, get_settings


def test_usage_metering_overage_and_failover_cap(tmp_path: Path) -> None:
    shutil.copytree("configs/clients", tmp_path / "clients")
    get_auth_storage.cache_clear()
    get_billing_storage.cache_clear()

    settings = AppSettings(
        app_env="test",
        auth_mode="enforced",
        client_configs_dir=tmp_path / "clients",
        bootstrap_superadmin_email="admin@irecep.test",
        bootstrap_superadmin_password="AdminPassword123!",
        database_url="",
    )
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings

    client = TestClient(app)
    signup = client.post(
        "/api/v1/auth/signup",
        json={
            "full_name": "Rohan Builders",
            "email": "rohan@builders.in",
            "phone": "+919848055667",
            "password": "BuildersPass#2026",
            "agency_name": "Rohan Realty",
            "vertical": "real_estate",
            "city": "Hyderabad",
        },
    )
    assert signup.status_code == 201
    cid = signup.json()["client_id"]
    assert client.post("/api/v1/auth/mobile/verify-otp", json={"otp": signup.json()["dev_otp_preview"]}).status_code == 200

    # Switch to Pilot plan (100 mins included, ₹14/min overage)
    sub = client.put(
        f"/api/v1/clients/{cid}/subscription",
        json={
            "plan_code": "pilot",
            "billing_cycle": "monthly",
            "overage_policy": "auto_overage",
            "gstin": "36AABCU9603R1ZM",
            "billing_email": "accounts@builders.in",
        },
    )
    assert sub.status_code == 200
    assert sub.json()["subscription"]["included_voice_minutes"] == 100
    assert sub.json()["subscription"]["gstin"] == "36AABCU9603R1ZM"

    # Booking dispatches WhatsApp + SMS -> metered automatically in usage_ledger
    bk = client.post(
        "/api/v1/bookings",
        json={
            "client_id": cid,
            "project_name": "Signature Residence Phase 1",
            "prospect_name": "Sita Ram",
            "prospect_phone": "+919900112233",
            "scheduled_start": "2026-12-22T10:00:00",
        },
    )
    assert bk.status_code == 201

    u1 = client.get(f"/api/v1/clients/{cid}/usage").json()
    assert u1["usage"]["whatsapp_sent"] == 2
    assert u1["usage"]["sms_sent"] == 2
    assert u1["usage"]["notifications_used"] == 4

    # Record 85 minutes (85%) -> warning_80; duplicate idempotency key does NOT double count
    c1 = client.post(
        f"/api/v1/clients/{cid}/usage/record-call",
        json={"call_session_id": "call-001", "duration_seconds": 85 * 60},
    )
    assert c1.status_code == 201
    assert c1.json()["recorded"] is True
    assert c1.json()["summary"]["usage"]["voice_minutes_used"] == 85
    assert c1.json()["summary"]["usage"]["quota_alert"] == "warning_80"

    c1_dup = client.post(
        f"/api/v1/clients/{cid}/usage/record-call",
        json={"call_session_id": "call-001", "duration_seconds": 85 * 60},
    )
    assert c1_dup.status_code == 201
    assert c1_dup.json()["recorded"] is False
    assert c1_dup.json()["summary"]["usage"]["voice_minutes_used"] == 85

    # Record 20 more minutes -> 105 mins total (5 overage mins @ ₹14/min = ₹70)
    c2 = client.post(
        f"/api/v1/clients/{cid}/usage/record-call",
        json={"call_session_id": "call-002", "duration_seconds": 20 * 60},
    )
    assert c2.status_code == 201
    s2 = c2.json()["summary"]["usage"]
    assert s2["voice_minutes_used"] == 105
    assert s2["overage_minutes"] == 5
    assert s2["overage_inr"] == 70.0
    assert s2["quota_alert"] == "overage_active"
    assert s2["should_failover"] is False

    # Switch overage_policy to failover_cap -> triggers graceful RM failover
    pol = client.put(
        f"/api/v1/clients/{cid}/subscription",
        json={"overage_policy": "failover_cap"},
    )
    assert pol.status_code == 200
    assert pol.json()["usage"]["quota_alert"] == "failover_cap_reached"
    assert pol.json()["usage"]["should_failover"] is True

    # Non-superadmin cannot view /api/v1/admin/usage
    assert client.get("/api/v1/admin/usage").status_code == 403

    # Superadmin sees cross-tenant MRR and overage cleanly
    sa = TestClient(app)
    sa.post(
        "/api/v1/auth/login",
        json={"email": "admin@irecep.test", "password": "AdminPassword123!"},
    )
    adm = sa.get("/api/v1/admin/usage")
    assert adm.status_code == 200
    body = adm.json()
    assert body["totals"]["overage_inr"] == 70.0
    assert any(t["client_id"] == cid and t["overage_inr"] == 70.0 for t in body["tenants"])
