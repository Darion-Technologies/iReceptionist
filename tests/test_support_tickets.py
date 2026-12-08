"""Tests for Step 7 in-portal support ticketing, call transcript flagging, and SLAs."""

from __future__ import annotations

import shutil
from pathlib import Path

from fastapi.testclient import TestClient

from ireceptionist.api.app import create_app
from ireceptionist.api.auth_routes import get_auth_storage
from ireceptionist.api.billing_routes import get_billing_storage
from ireceptionist.api.support_routes import get_support_storage
from ireceptionist.settings import AppSettings, get_settings


def test_support_tickets_sla_call_linking_and_triage(tmp_path: Path) -> None:
    shutil.copytree("configs/clients", tmp_path / "clients")
    get_auth_storage.cache_clear()
    get_billing_storage.cache_clear()
    get_support_storage.cache_clear()

    settings = AppSettings(
        app_env="test",
        auth_mode="enforced",
        client_configs_dir=tmp_path / "clients",
        bootstrap_superadmin_email="sa@irecep.test",
        bootstrap_superadmin_password="SuperPassword123!",
        database_url="",
    )
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings

    owner = TestClient(app)
    signup = owner.post(
        "/api/v1/auth/signup",
        json={
            "full_name": "Kaveri Clinic",
            "email": "ops@kavericlinic.in",
            "phone": "+919848033445",
            "password": "ClinicPassword#2026",
            "agency_name": "Kaveri Health Clinic",
            "vertical": "clinic",
            "city": "Hyderabad",
        },
    )
    assert signup.status_code == 201
    cid = signup.json()["client_id"]
    assert owner.post("/api/v1/auth/mobile/verify-otp", json={"otp": signup.json()["dev_otp_preview"]}).status_code == 200

    # Growth default tier includes 7-day support SLA
    sup = owner.get(f"/api/v1/clients/{cid}/support")
    assert sup.status_code == 200
    assert sup.json()["sla"]["coverage"] == "7 Days/Week, 9 AM–9 PM IST"
    assert sup.json()["sla"]["p1_sla"] == "< 1 hour"

    # Upgrade to Enterprise updates SLA dynamically
    owner.put(f"/api/v1/clients/{cid}/subscription", json={"plan_code": "enterprise"})
    sup_ent = owner.get(f"/api/v1/clients/{cid}/support").json()
    assert sup_ent["sla"]["p1_sla"] == "< 30 minutes"

    # Create a ticket linked to a specific call transcript ("outage" auto-sets priority p1)
    created = owner.post(
        f"/api/v1/clients/{cid}/support/tickets",
        json={
            "category": "outage",
            "subject": "Inbound ring dropped before greeting",
            "description": "Caller heard silence for 6 seconds on call session cs-99.",
            "call_session_id": "cs-99",
        },
    )
    assert created.status_code == 201
    ticket = created.json()
    assert ticket["priority"] == "p1"
    assert ticket["call_session_id"] == "cs-99"
    assert ticket["status"] == "open"

    # Client owner cannot access admin support queue or another client's support
    assert owner.get("/api/v1/admin/support/tickets").status_code == 403
    assert owner.get("/api/v1/clients/darion_demo_realty/support").status_code == 403

    # Superadmin views queue and resolves ticket
    sa = TestClient(app)
    sa.post(
        "/api/v1/auth/login",
        json={"email": "sa@irecep.test", "password": "SuperPassword123!"},
    )
    queue = sa.get("/api/v1/admin/support/tickets").json()
    assert queue["counts"]["p1_open"] == 1
    assert any(t["id"] == ticket["id"] for t in queue["tickets"])

    resolved = sa.patch(
        f"/api/v1/admin/support/tickets/{ticket['id']}",
        json={"status": "resolved"},
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"
    assert resolved.json()["resolved_at"] is not None
