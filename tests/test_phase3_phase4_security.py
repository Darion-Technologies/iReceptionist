"""Tests completing Phase 3 (branches/departments/audit RLS) and Phase 4 (lockout/email verify/invites/PKCE)."""

from __future__ import annotations

import hashlib
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from ireceptionist.api.app import create_app
from ireceptionist.api.auth_routes import get_auth_storage
from ireceptionist.integrations.auth_storage import AuthStorage
from ireceptionist.integrations.google_oauth import (
    build_google_auth_url,
    create_signed_state,
    generate_pkce_pair,
    verify_signed_state_with_pkce,
)
from ireceptionist.integrations.pg_pool import close_all_pg_pools, pg_connection
from ireceptionist.settings import AppSettings, get_settings


def _phase34_settings(tmp_path: Path) -> AppSettings:
    configs_dir = tmp_path / "clients"
    configs_dir.mkdir(parents=True, exist_ok=True)
    for fname in ("darion_demo_realty.yaml", "acme_clinic.yaml"):
        src = Path("configs/clients") / fname
        if src.is_file():
            shutil.copy(src, configs_dir / fname)
    return AppSettings(
        _env_file=None,
        app_env="test",
        auth_mode="enforced",
        auth_session_secret="phase34-super-secret-signing-key-32-bytes",
        active_client_id="darion_demo_realty",
        client_configs_dir=configs_dir,
        google_oauth_client_id="123456.apps.googleusercontent.com",
        google_oauth_client_secret="google-secret-xyz",
        database_url="",
    )


def test_pkce_state_roundtrip_and_oauth_urls(tmp_path: Path) -> None:
    cfg = _phase34_settings(tmp_path)
    verifier, challenge = generate_pkce_pair()
    assert len(verifier) >= 43
    expected_challenge = (
        __import__("base64")
        .urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .decode("ascii")
        .rstrip("=")
    )
    assert challenge == expected_challenge

    state = create_signed_state(
        client_id="darion_demo_realty",
        return_to="/client/darion_demo_realty",
        settings=cfg,
        pkce_verifier=verifier,
    )
    assert verifier not in state
    cid, ret, recovered = verify_signed_state_with_pkce(state, cfg)
    assert cid == "darion_demo_realty"
    assert ret == "/client/darion_demo_realty"
    assert recovered == verifier

    auth_url = build_google_auth_url(
        client_id=cfg.google_oauth_client_id,
        redirect_uri="https://app.example/callback",
        state=state,
        code_challenge=challenge,
    )
    qs = parse_qs(urlparse(auth_url).query)
    assert qs["code_challenge"] == [challenge]
    assert qs["code_challenge_method"] == ["S256"]


def test_brute_force_lockout_email_verification_invites_org_and_audit(tmp_path: Path) -> None:
    cfg = _phase34_settings(tmp_path)
    store = AuthStorage(sqlite_path=str(tmp_path / "phase34.db"))
    get_auth_storage.cache_clear()
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: cfg
    app.dependency_overrides[get_auth_storage] = lambda: store
    client = TestClient(app)

    # 1. Signup -> creates user (unverified) and sets session cookie
    signup = client.post(
        "/api/v1/auth/signup",
        json={
            "full_name": "Priya Owner",
            "email": "priya@phase34.example",
            "phone": "+919811112222",
            "password": "StrongPassword!1",
            "agency_name": "Phase34 Realty",
            "vertical": "real_estate",
            "city": "Hyderabad",
        },
    )
    assert signup.status_code == 201
    user_payload = signup.json()["user"]
    client_id = signup.json()["client_id"]
    user_id = user_payload["id"]
    assert user_payload["email_verified"] is False
    assert client.post("/api/v1/auth/mobile/verify-otp", json={"otp": signup.json()["dev_otp_preview"]}).status_code == 200

    # Verify email via verification token
    verify_tok = store.create_email_verification_token(user_id)
    verified = client.post("/api/v1/auth/verify-email", json={"token": verify_tok})
    assert verified.status_code == 200
    assert verified.json()["verified"] is True
    assert verified.json()["user"]["email_verified"] is True

    # Single-use token cannot be replayed
    replay = client.post("/api/v1/auth/verify-email", json={"token": verify_tok})
    assert replay.status_code == 400

    # 2. Branches & Departments CRUD + Audit logs
    branch = client.post(
        f"/api/v1/clients/{client_id}/branches",
        json={"name": "Jubilee Hills Flagship", "city": "Hyderabad", "telephony_did": "+914099887766"},
    )
    assert branch.status_code == 201
    branch_id = branch.json()["id"]

    dept = client.post(
        f"/api/v1/clients/{client_id}/departments",
        json={"name": "Luxury Villas", "branch_id": branch_id, "escalation_phone": "+919800001111"},
    )
    assert dept.status_code == 201
    assert dept.json()["branch_id"] == branch_id

    assert len(client.get(f"/api/v1/clients/{client_id}/branches").json()) == 1
    assert len(client.get(f"/api/v1/clients/{client_id}/departments").json()) == 1

    # 3. Invite creation, listing, and revocation blocks later acceptance
    inv = client.post(
        f"/api/v1/clients/{client_id}/invites",
        json={"email": "revoked.rm@phase34.example", "role": "rm_coordinator"},
    )
    assert inv.status_code == 201
    inv_token = inv.json()["token"]
    invites_list = client.get(f"/api/v1/clients/{client_id}/invites").json()
    assert len(invites_list) == 1
    assert invites_list[0]["status"] == "pending"

    rev = client.delete(f"/api/v1/clients/{client_id}/invites/{inv_token}")
    assert rev.status_code == 200
    invites_after = client.get(f"/api/v1/clients/{client_id}/invites").json()
    assert invites_after[0]["status"] == "revoked"

    assert client.get(f"/api/v1/auth/invites/{inv_token}").status_code == 404
    accept_revoked = client.post(
        f"/api/v1/auth/invites/{inv_token}/accept",
        json={"full_name": "Late RM", "phone": "+919900000000", "password": "Password123!"},
    )
    assert accept_revoked.status_code == 404

    # Audit log captures signup, verification, branch, dept, and invite revocation
    audit = client.get(f"/api/v1/clients/{client_id}/audit-logs")
    assert audit.status_code == 200
    events = {row["event_type"] for row in audit.json()}
    assert {
        "auth.signup",
        "auth.email_verified",
        "org.branch_created",
        "org.department_created",
        "team.invite_revoked",
    }.issubset(events)

    # Google SSO start URL includes S256 PKCE code_challenge
    sso_resp = client.get("/api/v1/auth/google/start?mode=json")
    assert sso_resp.status_code == 200
    sso_qs = parse_qs(urlparse(sso_resp.json()["auth_url"]).query)
    assert sso_qs["code_challenge_method"] == ["S256"]

    # 4. Brute-force lockout on repeated failed passwords
    client.post("/api/v1/auth/logout")
    for attempt in range(4):
        bad = client.post(
            "/api/v1/auth/login",
            json={"email": "priya@phase34.example", "password": f"WrongPass{attempt}"},
        )
        assert bad.status_code == 401
    fifth = client.post(
        "/api/v1/auth/login",
        json={"email": "priya@phase34.example", "password": "WrongPass5"},
    )
    assert fifth.status_code == 429

    # Even valid password stays blocked while locked
    locked_valid = client.post(
        "/api/v1/auth/login",
        json={"email": "priya@phase34.example", "password": "StrongPassword!1"},
    )
    assert locked_valid.status_code == 429

    # Password reset clears lockout and allows sign-in
    reset_tok, _ = store.create_password_reset_token("priya@phase34.example") or ("", None)
    assert client.post(
        "/api/v1/auth/reset-password",
        json={"token": reset_tok, "new_password": "RecoveredPassword!2"},
    ).status_code == 200
    ok_login = client.post(
        "/api/v1/auth/login",
        json={"email": "priya@phase34.example", "password": "RecoveredPassword!2"},
    )
    assert ok_login.status_code == 200


def test_live_postgres_005_rls_audit_branches_lockout() -> None:
    dsn = get_settings().database_url.strip()
    if not dsn.startswith(("postgresql://", "postgres://")):
        pytest.skip("DATABASE_URL is not configured for live PostgreSQL 005 test.")

    tag = uuid4().hex[:8]
    tenant_a = f"p34_a_{tag}"
    tenant_b = f"p34_b_{tag}"
    email = f"p34_{tag}@darion.example"
    auth = AuthStorage(database_url=dsn)
    user_id = ""
    invite_token = ""

    try:
        user = auth.create_user(email=email, password="InitPassword!9", full_name="Live Phase34")
        user_id = user.id
        v_tok = auth.create_email_verification_token(user_id)
        verified_user = auth.verify_email_token(v_tok)
        assert verified_user is not None and verified_user.email_verified_at is not None

        for _ in range(5):
            attempts, locked_until = auth.record_failed_login(user_id)
        assert attempts == 5 and locked_until is not None and locked_until > datetime.now(UTC) - timedelta(seconds=5)
        auth.reset_failed_logins(user_id)
        reloaded = auth.get_user_by_id(user_id)
        assert reloaded is not None and reloaded.failed_login_attempts == 0 and reloaded.locked_until is None

        inv = auth.create_invite(client_id=tenant_a, email=f"inv_{tag}@darion.example", role="viewer")
        invite_token = inv.token
        assert auth.revoke_invite(tenant_a, invite_token) is True
        fetched_inv = auth.get_invite(invite_token)
        assert fetched_inv is not None and fetched_inv.revoked_at is not None

        b_a = auth.create_branch(client_id=tenant_a, name=f"Branch A {tag}", city="Hyderabad")
        b_b = auth.create_branch(client_id=tenant_b, name=f"Branch B {tag}", city="Bengaluru")
        auth.create_department(client_id=tenant_a, branch_id=b_a.id, name=f"Dept A {tag}")
        auth.log_security_event(event_type="auth.test_event", client_id=tenant_a, actor_user_id=user_id)
        auth.log_security_event(event_type="auth.test_event", client_id=tenant_b, actor_user_id=user_id)

        with pg_connection(dsn, tenant_id=tenant_a) as conn, conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_roles WHERE rolname = 'irecep_app'")
            if cur.fetchone() is not None:
                cur.execute("SET LOCAL ROLE irecep_app")
                cur.execute("SELECT id::text FROM branches WHERE id IN (%s::uuid, %s::uuid)", (b_a.id, b_b.id))
                assert [r[0] for r in cur.fetchall()] == [b_a.id]
                cur.execute("SELECT DISTINCT client_id FROM security_audit_logs WHERE client_id IN (%s, %s)", (tenant_a, tenant_b))
                assert [r[0] for r in cur.fetchall()] == [tenant_a]
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    cur.execute(
                        "INSERT INTO departments (client_id, name) VALUES (%s, %s)",
                        (tenant_b, f"Forged {tag}"),
                    )
                conn.rollback()
    finally:
        with pg_connection(dsn, tenant_id="*") as conn, conn.cursor() as cur:
            for tbl in ("security_audit_logs", "departments", "branches"):
                cur.execute(f"DELETE FROM {tbl} WHERE client_id IN (%s, %s)", (tenant_a, tenant_b))
            if invite_token:
                cur.execute("DELETE FROM team_invites WHERE token = %s", (invite_token,))
            if user_id:
                cur.execute("DELETE FROM users WHERE id = %s::uuid", (user_id,))
            conn.commit()
        close_all_pg_pools()
