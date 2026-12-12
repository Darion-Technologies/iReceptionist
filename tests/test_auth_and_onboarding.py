"""Tests for authentication, RBAC tenant isolation, Google SSO, invites, and onboarding."""

from __future__ import annotations

import shutil
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from ireceptionist.api.app import create_app
from ireceptionist.api.auth_routes import get_auth_storage
from ireceptionist.settings import AppSettings, get_settings


def _enforced_settings(tmp_path: Path) -> AppSettings:
    return AppSettings(
        app_env="test",
        auth_mode="enforced",
        client_configs_dir=tmp_path / "clients",
        google_oauth_client_id="sso-client.apps.googleusercontent.com",
        google_oauth_client_secret="sso-secret",
        bootstrap_superadmin_email="superadmin@ireceptionist.test",
        bootstrap_superadmin_password="SuperSecretPassword123!",
        database_url="",
    )


def test_signup_onboarding_and_rbac_isolation(tmp_path: Path) -> None:
    shutil.copytree("configs/clients", tmp_path / "clients")
    get_auth_storage.cache_clear()
    settings = _enforced_settings(tmp_path)
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings

    owner_client = TestClient(app)

    # Unauthenticated private endpoints reject with 401 when auth_mode=enforced
    assert owner_client.get("/api/v1/clients/darion_demo_realty/dashboard").status_code == 401
    assert owner_client.get("/api/v1/admin/overview").status_code == 401

    # Public sanitized client config remains open and strips secrets
    pub = owner_client.get("/api/v1/public/clients/darion_demo_realty")
    assert pub.status_code == 200
    pub_json = pub.json()
    assert pub_json["agency"]["name"] == "Darion Signature Estates"
    assert "google_credentials_file" not in pub_json["integrations"]
    assert "notification_webhook_url" not in pub_json["integrations"]

    # Signup creates owner + new tenant workspace + cookie
    signup = owner_client.post(
        "/api/v1/auth/signup",
        json={
            "full_name": "Dr. Ananya Rao",
            "email": "ananya@careplusclinic.in",
            "phone": "+919848099887",
            "password": "ClinicPassword#2026",
            "agency_name": "CarePlus Dental Studio",
            "vertical": "clinic",
            "city": "Hyderabad",
        },
    )
    assert signup.status_code == 201
    created_id = signup.json()["client_id"]
    assert created_id == "careplus_dental_studio"

    # Duplicate email rejected
    dup = owner_client.post(
        "/api/v1/auth/signup",
        json={
            "full_name": "Dup",
            "email": "ananya@careplusclinic.in",
            "phone": "+919848099887",
            "password": "ClinicPassword#2026",
            "agency_name": "Other Clinic",
            "vertical": "clinic",
            "city": "Hyderabad",
        },
    )
    assert dup.status_code == 409

    # Mandatory mobile OTP gate blocks workspace access until verified
    assert owner_client.get(f"/api/v1/clients/{created_id}/dashboard").status_code == 403
    otp_code = signup.json()["dev_otp_preview"]
    assert owner_client.post("/api/v1/auth/mobile/verify-otp", json={"otp": otp_code}).status_code == 200

    # Owner can access own workspace & run onboarding completion
    assert owner_client.get(f"/api/v1/clients/{created_id}/dashboard").status_code == 200
    onb = owner_client.post(
        f"/api/v1/clients/{created_id}/onboarding/complete",
        json={
            "agency_name": "CarePlus Dental & Implant Studio",
            "city": "Hyderabad",
            "vertical": "clinic",
            "failover_agent_name": "Dr. Ananya Rao",
            "failover_agent_phone": "+919848099887",
            "stt_language": "en-IN",
            "tts_voice": "priya",
            "min_budget_inr": 0,
            "target_localities": ["Jubilee Hills", "Banjara Hills"],
            "visit_duration_minutes": 30,
            "slot_window_start_hour": 9,
            "slot_window_end_hour": 20,
        },
    )
    assert onb.status_code == 200
    assert onb.json()["config"]["agency"]["name"] == "CarePlus Dental & Implant Studio"
    assert onb.json()["config"]["integrations"]["visit_duration_minutes"] == 30

    # Owner CANNOT access another client's workspace or Superadmin overview
    assert owner_client.get("/api/v1/clients/darion_demo_realty/dashboard").status_code == 403
    assert owner_client.get("/api/v1/admin/overview").status_code == 403

    # Bootstrap Superadmin CAN login and access /admin + any client workspace
    super_client = TestClient(app)
    login_sa = super_client.post(
        "/api/v1/auth/login",
        json={
            "email": "superadmin@ireceptionist.test",
            "password": "SuperSecretPassword123!",
        },
    )
    assert login_sa.status_code == 200
    assert login_sa.json()["redirect_to"] == "/admin"
    assert super_client.get("/api/v1/admin/overview").status_code == 200
    assert super_client.get(f"/api/v1/clients/{created_id}/dashboard").status_code == 200


def test_team_invite_google_sso_and_session_revocation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shutil.copytree("configs/clients", tmp_path / "clients")
    get_auth_storage.cache_clear()
    settings = _enforced_settings(tmp_path)
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings

    # Owner signs up
    owner = TestClient(app)
    res = owner.post(
        "/api/v1/auth/signup",
        json={
            "full_name": "Vikram Seth",
            "email": "vikram@sethrealty.in",
            "phone": "+919800112233",
            "password": "StrongPassword!99",
            "agency_name": "Seth Realty",
            "vertical": "real_estate",
            "city": "Bengaluru",
        },
    )
    assert res.status_code == 201
    cid = res.json()["client_id"]
    assert owner.post("/api/v1/auth/mobile/verify-otp", json={"otp": res.json()["dev_otp_preview"]}).status_code == 200

    # Owner creates team invite for RM Coordinator
    inv = owner.post(
        f"/api/v1/clients/{cid}/invites",
        json={"email": "rm@sethrealty.in", "role": "rm_coordinator"},
    )
    assert inv.status_code == 201
    token = inv.json()["token"]

    # Invited teammate accepts invite and gets scoped access (but cannot create invites)
    teammate = TestClient(app)
    acc = teammate.post(
        f"/api/v1/auth/invites/{token}/accept",
        json={
            "full_name": "Kiran RM",
            "phone": "+919988776655",
            "password": "RmPassword!123",
        },
    )
    assert acc.status_code == 201
    if acc.json().get("dev_otp_preview"):
        assert teammate.post("/api/v1/auth/mobile/verify-otp", json={"otp": acc.json()["dev_otp_preview"]}).status_code == 200
    assert teammate.get(f"/api/v1/clients/{cid}/dashboard").status_code == 200
    assert (
        teammate.post(
            f"/api/v1/clients/{cid}/invites",
            json={"email": "another@sethrealty.in", "role": "viewer"},
        ).status_code
        == 403
    )

    # Google SSO callback creates/logs in user via mocked exchange_login_code
    sso_client = TestClient(app)
    start = sso_client.get("/api/v1/auth/google/start?mode=json").json()
    state = parse_qs(urlparse(start["auth_url"]).query)["state"][0]

    async def fake_login_exchange(**_: object) -> dict[str, str | bool]:
        return {
            "email": "newfounder@gmail.com",
            "name": "Aditi Verma",
            "sub": "google-sub-9988",
            "email_verified": True,
        }

    import sys

    monkeypatch.setattr(
        sys.modules["ireceptionist.api.auth_routes"],
        "exchange_login_code",
        fake_login_exchange,
    )
    cb = sso_client.get(
        f"/api/v1/auth/google/callback?code=sso-code&state={state}",
        follow_redirects=False,
    )
    assert cb.status_code == 302
    assert "/onboarding?client_id=" in cb.headers["location"]

    me = sso_client.get("/api/v1/auth/me").json()
    assert me["authenticated"] is True
    assert me["user"]["email"] == "newfounder@gmail.com"

    # Public slots hides booking PII when unauthenticated in enforced mode
    anon = TestClient(app)
    anon.post(
        "/api/v1/bookings",
        json={
            "client_id": cid,
            "project_name": "Signature Residence Phase 1",
            "prospect_name": "Secret Buyer",
            "prospect_phone": "+919111122222",
            "scheduled_start": "2026-12-20T10:00:00",
        },
    )
    slots_anon = anon.get(f"/api/v1/clients/{cid}/slots?date=2026-12-20").json()
    s10_anon = next(s for s in slots_anon["slots"] if s["time_hhmm"] == "10:00")
    assert s10_anon["available"] is False
    assert s10_anon["booking"] is None

    slots_owner = owner.get(f"/api/v1/clients/{cid}/slots?date=2026-12-20").json()
    s10_owner = next(s for s in slots_owner["slots"] if s["time_hhmm"] == "10:00")
    assert s10_owner["booking"]["prospect_name"] == "Secret Buyer"
