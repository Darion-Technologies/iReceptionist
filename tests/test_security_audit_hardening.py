"""TDD security hardening regression tests covering P0/P1 audit findings."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import shutil
import socket
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from ireceptionist.api.app import create_app
from ireceptionist.api.auth_routes import get_auth_storage
from ireceptionist.api.billing_routes import get_billing_storage
from ireceptionist.api.deps import (
    get_evaluation_storage,
    get_knowledge_storage,
    get_operations_storage,
    get_prompt_builder_storage,
    get_storage,
)
from ireceptionist.api.rate_limit import get_client_ip
from ireceptionist.integrations.messaging import (
    MessagingDispatcher,
    post_outbound_webhook,
    validate_outbound_webhook_url,
)
from ireceptionist.settings import AppSettings, get_settings


def _clear_caches() -> None:
    for fn in (
        get_auth_storage,
        get_billing_storage,
        get_storage,
        get_operations_storage,
        get_knowledge_storage,
        get_evaluation_storage,
        get_prompt_builder_storage,
    ):
        fn.cache_clear()


def _base_settings(tmp_path: Path, **overrides: Any) -> AppSettings:
    defaults: dict[str, Any] = {
        "_env_file": None,
        "app_env": "test",
        "auth_mode": "enforced",
        "auth_session_secret": "test-super-secret-signing-key-32-chars",
        "client_configs_dir": tmp_path / "clients",
        "sqlite_db_path": tmp_path / "test.db",
        "google_tokens_dir": tmp_path / "google_oauth",
        "bootstrap_superadmin_email": "sa@irecep.test",
        "bootstrap_superadmin_password": "SuperPassword123!",
        "database_url": "",
    }
    defaults.update(overrides)
    return AppSettings(**defaults)


def _signup_verified_owner(
    client: TestClient,
    *,
    email: str,
    phone: str,
    agency: str,
    password: str = "StrongPass#2026",
) -> str:
    res = client.post(
        "/api/v1/auth/signup",
        json={
            "full_name": f"{agency} Owner",
            "email": email,
            "phone": phone,
            "password": password,
            "agency_name": agency,
            "vertical": "real_estate",
            "city": "Hyderabad",
        },
    )
    assert res.status_code == 201, res.text
    cid = res.json()["client_id"]
    ver = client.post("/api/v1/auth/mobile/verify-otp", json={"otp": res.json()["dev_otp_preview"]})
    assert ver.status_code == 200, ver.text
    return cid


def _cf_sign(secret: str, timestamp: str, body_bytes: bytes) -> str:
    digest = hmac.new(
        secret.encode("utf-8"),
        timestamp.encode("utf-8") + body_bytes,
        hashlib.sha256,
    ).digest()
    return base64.b64encode(digest).decode("utf-8")


def test_invite_accept_prevents_existing_user_takeover(tmp_path: Path) -> None:
    shutil.copytree("configs/clients", tmp_path / "clients")
    _clear_caches()
    settings = _base_settings(tmp_path)
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings

    owner = TestClient(app)
    cid = _signup_verified_owner(
        owner, email="owner@alpha.in", phone="+919848011101", agency="Alpha Realty"
    )

    # Create pending invite for a future user
    inv = owner.post(
        f"/api/v1/clients/{cid}/invites",
        json={"email": "victim@alpha.in", "role": "client_manager"},
    )
    assert inv.status_code == 201
    token = inv.json()["token"]

    # Victim independently signs up before invite is accepted
    victim = TestClient(app)
    _signup_verified_owner(
        victim,
        email="victim@alpha.in",
        phone="+919848011102",
        agency="Victim Org",
        password="VictimRealPassword#99",
    )

    # Attacker with invite token tries to hijack existing victim account using wrong password
    attacker = TestClient(app)
    hijack = attacker.post(
        f"/api/v1/auth/invites/{token}/accept",
        json={
            "full_name": "Attacker",
            "phone": "+919848011199",
            "password": "WrongPassword123!",
        },
    )
    assert hijack.status_code in (401, 403, 409)
    assert attacker.get("/api/v1/auth/me").json()["authenticated"] is False


def test_client_manager_cannot_promote_to_owner_or_demote_sole_owner(tmp_path: Path) -> None:
    shutil.copytree("configs/clients", tmp_path / "clients")
    _clear_caches()
    settings = _base_settings(tmp_path)
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings

    owner = TestClient(app)
    cid = _signup_verified_owner(
        owner, email="owner@beta.in", phone="+919848022201", agency="Beta Realty"
    )

    mgr = TestClient(app)
    _signup_verified_owner(
        mgr, email="mgr@beta.in", phone="+919848022202", agency="Mgr Side Org"
    )
    add_mgr = owner.post(
        f"/api/v1/clients/{cid}/invites",
        json={"email": "mgr@beta.in", "role": "client_manager"},
    )
    assert add_mgr.status_code == 201

    members = owner.get(f"/api/v1/clients/{cid}/members").json()
    mgr_mem = next(m for m in members if m["email"] == "mgr@beta.in")
    owner_mem = next(m for m in members if m["email"] == "owner@beta.in")

    # Manager cannot promote self to client_owner
    promo = mgr.patch(
        f"/api/v1/clients/{cid}/members/{mgr_mem['id']}",
        json={"role": "client_owner"},
    )
    assert promo.status_code == 403

    # Manager cannot demote an owner
    demote = mgr.patch(
        f"/api/v1/clients/{cid}/members/{owner_mem['id']}",
        json={"role": "viewer"},
    )
    assert demote.status_code == 403

    invite_url = f"/api/v1/clients/{cid}/invites"
    assert mgr.post(invite_url, json={"email": "mgr@beta.in", "role": "client_owner"}).status_code == 403
    preserved = mgr.post(invite_url, json={"email": "owner@beta.in", "role": "viewer"})
    assert preserved.status_code == 201
    assert preserved.json()["role"] == "client_owner"
    assert mgr.delete(f"/api/v1/clients/{cid}/members/{owner_mem['id']}").status_code == 403

    # Sole owner cannot demote themselves below client_owner
    self_demote = owner.patch(
        f"/api/v1/clients/{cid}/members/{owner_mem['id']}",
        json={"role": "viewer"},
    )
    assert self_demote.status_code == 409


def test_google_sso_requires_verified_account_linking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shutil.copytree("configs/clients", tmp_path / "clients")
    _clear_caches()
    settings = _base_settings(tmp_path, google_oauth_client_id="test-id", google_oauth_client_secret="test-secret")
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    verification_tokens: list[str] = []

    def capture_verification_email(to_email: str, subject: str, message: str, settings: AppSettings) -> None:
        verification_tokens.append(message.split("token=", 1)[1].strip())

    monkeypatch.setattr("ireceptionist.api.auth_routes._send_auth_email", capture_verification_email)
    registered = TestClient(app)
    _signup_verified_owner(registered, email="target@example.org", phone="+919848022203", agency="SSO Realty")

    async def exchange(**_: object) -> dict[str, str | bool]:
        return {"email": "target@example.org", "sub": "verified-google-id", "email_verified": True}

    monkeypatch.setattr("ireceptionist.api.auth_routes.exchange_login_code", exchange)
    visitor = TestClient(app)
    def start(browser: TestClient) -> dict[str, str]:
        result = browser.get("/api/v1/auth/google/start?mode=json").json()
        state = parse_qs(urlsplit(result["auth_url"]).query)["state"][0]
        return {"code": "test", "state": state}

    callback = start(visitor)
    other_browser = TestClient(app)
    rejected = other_browser.get("/api/v1/auth/google/callback", params=callback, follow_redirects=False)
    assert "session+changed" in rejected.headers["location"]
    rejected = visitor.get("/api/v1/auth/google/callback", params=callback, follow_redirects=False)
    assert rejected.headers["location"].startswith("/login?auth_error=")
    assert visitor.get("/api/v1/auth/me").json()["authenticated"] is False
    assert registered.post("/api/v1/auth/verify-email", json={"token": verification_tokens[0]}).status_code == 200
    linked = registered.get("/api/v1/auth/google/callback", params=start(registered), follow_redirects=False)
    assert not linked.headers["location"].startswith("/login?auth_error=")
    assert registered.get("/api/v1/auth/me").json()["user"]["google_connected"] is True
    signed_in = visitor.get("/api/v1/auth/google/callback", params=start(visitor), follow_redirects=False)
    assert not signed_in.headers["location"].startswith("/login?auth_error=")
    assert visitor.get("/api/v1/auth/me").json()["authenticated"] is True


def test_outbound_webhook_uses_checked_address_and_preserves_tls_hostname(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def resolve(*args: Any, **kwargs: Any) -> list[tuple]:
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 8443))]

    def handle(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "93.184.216.34"
        assert request.url.port == 8443
        assert request.headers["host"] == "hooks.example.org:8443"
        assert request.extensions["sni_hostname"] == "hooks.example.org"
        return httpx.Response(204)

    client_type = httpx.AsyncClient

    def client(**kwargs: Any) -> httpx.AsyncClient:
        assert kwargs["trust_env"] is False
        assert kwargs["follow_redirects"] is False
        return client_type(transport=httpx.MockTransport(handle), **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    monkeypatch.setattr(httpx, "AsyncClient", client)
    response = asyncio.run(post_outbound_webhook("https://hooks.example.org:8443/path", timeout=5, payload={}))
    assert response.status_code == 204
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: [])
    with pytest.raises(ValueError, match="could not be resolved"):
        asyncio.run(post_outbound_webhook("https://hooks.example.org:8443/path", timeout=5, payload={}))


def test_cashfree_webhook_replay_timestamp_and_amount_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shutil.copytree("configs/clients", tmp_path / "clients")
    _clear_caches()
    secret = "cfsk_hardening_secret_123"
    settings = _base_settings(
        tmp_path,
        cashfree_app_id="cf_app_test",
        cashfree_secret_key=secret,
        cashfree_env="sandbox",
    )
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings

    owner = TestClient(app)
    cid = _signup_verified_owner(
        owner, email="fin@gamma.in", phone="+919848033301", agency="Gamma Realty"
    )

    billing = get_billing_storage(settings)
    inv = billing.create_invoice(
        client_id=cid,
        subtotal_inr=12999.0,
        status="issued",
        cashfree_order_id="cf_order_gamma_1",
        plan_code="growth",
        billing_cycle="monthly",
        gst_rate=0.18,
    )

    body = json.dumps(
        {
            "type": "PAYMENT_SUCCESS_WEBHOOK",
            "data": {
                "order": {
                    "order_id": "cf_order_gamma_1",
                    "order_tags": {"client_id": cid, "plan_code": "growth", "billing_cycle": "monthly"},
                },
                "payment": {"cf_payment_id": "cf_pay_gamma_1", "payment_status": "SUCCESS"},
            },
        }
    ).encode("utf-8")

    # 1. Stale webhook timestamp (> 5 minutes old) must be rejected
    stale_ts = str(int(time.time()) - 900)
    stale_sig = _cf_sign(secret, stale_ts, body)
    stale_res = owner.post(
        "/api/v1/billing/webhooks/cashfree",
        content=body,
        headers={"x-webhook-timestamp": stale_ts, "x-webhook-signature": stale_sig},
    )
    assert stale_res.status_code == 401

    # 2. Mismatched order amount from Cashfree order lookup must NOT mark invoice paid
    async def _fake_underpaid_order(*, order_id: str, settings: AppSettings) -> dict[str, Any]:
        return {
            "order_id": order_id,
            "order_status": "PAID",
            "order_amount": 1.0,  # tampered ₹1 payment vs ₹15,338.82 invoice
            "order_tags": {"client_id": cid},
            "cf_payment_id": "cf_pay_gamma_1",
        }

    import ireceptionist.api.billing_routes as billing_routes_mod

    monkeypatch.setattr(billing_routes_mod, "fetch_cashfree_order", _fake_underpaid_order)
    fresh_ts = str(int(time.time()))
    fresh_sig = _cf_sign(secret, fresh_ts, body)
    underpaid = owner.post(
        "/api/v1/billing/webhooks/cashfree",
        content=body,
        headers={
            "x-webhook-timestamp": fresh_ts,
            "x-webhook-signature": fresh_sig,
            "x-idempotency-key": "attacker-key-1",
        },
    )
    assert underpaid.status_code == 200
    assert underpaid.json().get("ignored") is True
    assert billing.get_invoice(inv.id).status == "issued"

    # 3. Varying attacker x-idempotency-key must NOT bypass dedup for same payment
    replay = owner.post(
        "/api/v1/billing/webhooks/cashfree",
        content=body,
        headers={
            "x-webhook-timestamp": fresh_ts,
            "x-webhook-signature": fresh_sig,
            "x-idempotency-key": "attacker-key-2",
        },
    )
    assert replay.status_code == 200
    assert replay.json().get("duplicate") is True


def test_google_credentials_file_and_ssrf_webhook_blocked(tmp_path: Path) -> None:
    shutil.copytree("configs/clients", tmp_path / "clients")
    _clear_caches()
    settings = _base_settings(tmp_path)
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings

    owner = TestClient(app)
    cid = _signup_verified_owner(
        owner, email="sec@delta.in", phone="+919848044401", agency="Delta Realty"
    )

    cfg = owner.get(f"/api/v1/clients/{cid}/config").json()
    cfg["integrations"]["google_credentials_file"] = str(
        tmp_path / "google_oauth" / "other_tenant.json"
    )
    res_path = owner.put(f"/api/v1/clients/{cid}/config", json=cfg)
    assert res_path.status_code == 422

    res_sync = owner.put(
        f"/api/v1/clients/{cid}/calendar-sync",
        json={
            "google_calendar_id": "primary",
            "google_credentials_file": "/etc/passwd",
        },
    )
    assert res_sync.status_code == 422

    # SSRF via notification_webhook_url blocked on config save and MessagingDispatcher
    cfg2 = owner.get(f"/api/v1/clients/{cid}/config").json()
    cfg2["integrations"]["notification_webhook_url"] = "http://169.254.169.254/latest/meta-data/"
    res_ssrf = owner.put(f"/api/v1/clients/{cid}/config", json=cfg2)
    assert res_ssrf.status_code == 422

    with pytest.raises(ValueError):
        validate_outbound_webhook_url("http://127.0.0.1:8000/internal")
    with pytest.raises(ValueError):
        validate_outbound_webhook_url("http://10.0.0.1/hook")
    assert MessagingDispatcher(provider="dry_run")._provider == "dry_run"


def test_demo_token_and_agent_builder_isolation_and_sanitization(tmp_path: Path) -> None:
    shutil.copytree("configs/clients", tmp_path / "clients")
    _clear_caches()
    settings = _base_settings(
        tmp_path,
        livekit_url="wss://lk.test",
        livekit_api_key="lk_key",
        livekit_api_secret="lk_secret",
    )
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings

    owner = TestClient(app)
    cid = _signup_verified_owner(
        owner, email="own@eps.in", phone="+919848055501", agency="Epsilon Realty"
    )

    # Unauthenticated /demo/token cannot target arbitrary tenant workspace
    anon = TestClient(app)
    bad_demo = anon.post(
        "/api/v1/demo/token",
        json={"client_id": cid, "participant_name": "Guest", "language": "en-IN"},
    )
    assert bad_demo.status_code == 403

    bad_lang = anon.post(
        "/api/v1/demo/token",
        json={"client_id": "darion_demo_realty", "participant_name": "Guest", "language": "fr-FR"},
    )
    assert bad_lang.status_code == 422

    # Unverified-phone user cannot invoke paid LLM agent-builder endpoint
    unverified = TestClient(app)
    su = unverified.post(
        "/api/v1/auth/signup",
        json={
            "full_name": "Unverified",
            "email": "unv@eps.in",
            "phone": "+919848055502",
            "password": "StrongPass#2026",
            "agency_name": "Unv Org",
            "vertical": "real_estate",
            "city": "Hyderabad",
        },
    )
    assert su.status_code == 201
    blocked_ab = unverified.post(
        "/api/v1/agent-builder/autonomous-run",
        json={"prompt": "Build an agent for Unv Org in Hyderabad", "auto_execute": False},
    )
    assert blocked_ab.status_code == 403

    # Verified owner creates run, then is removed from workspace -> loses access to run
    run_res = owner.post(
        "/api/v1/agent-builder/autonomous-run",
        json={"prompt": "Build a receptionist named Tara for Epsilon Realty", "client_id": cid, "auto_execute": False},
    )
    assert run_res.status_code == 201
    run_id = run_res.json()["run_id"]

    # Superadmin removes owner from workspace
    sa = TestClient(app)
    assert sa.post(
        "/api/v1/auth/login",
        json={"email": "sa@irecep.test", "password": "SuperPassword123!"},
    ).status_code == 200
    second = TestClient(app)
    _signup_verified_owner(second, email="other@eps.in", phone="+919848055503", agency="Other")
    sa.post(f"/api/v1/clients/{cid}/invites", json={"email": "other@eps.in", "role": "client_owner"})
    members = sa.get(f"/api/v1/clients/{cid}/members").json()
    old_owner_mem = next(m for m in members if m["email"] == "own@eps.in")
    assert sa.delete(f"/api/v1/clients/{cid}/members/{old_owner_mem['id']}").status_code == 200

    assert owner.get(f"/api/v1/agent-builder/runs/{run_id}").status_code == 403


def test_dpdp_and_lead_lookup_work_beyond_100_records(tmp_path: Path) -> None:
    shutil.copytree("configs/clients", tmp_path / "clients")
    _clear_caches()
    settings = _base_settings(tmp_path)
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings

    storage = get_storage(settings)
    owner = TestClient(app)
    cid = _signup_verified_owner(
        owner, email="dpdp@zeta.in", phone="+919848066601", agency="Zeta Realty"
    )

    oldest_call = storage.create_call_session(
        client_id=cid,
        room_name="oldest-room",
        caller_number="+919848099900",
        called_did="+914011112222",
    )
    oldest_lead = storage.save_lead(
        client_id=cid,
        caller_name="Oldest Caller",
        caller_phone="+919848099900",
        budget_min_inr=5000000,
        budget_max_inr=8000000,
        preferred_locations=["Banjara Hills"],
        asset_category="apartment",
        acquisition_timeline="1-3 months",
        qualification_status="qualified",
        call_session_id=oldest_call.id,
    )
    # Seed 105 newer records
    for idx in range(105):
        c = storage.create_call_session(
            client_id=cid,
            room_name=f"room-{idx}",
            caller_number=f"+9198000{idx:05d}",
            called_did="+914011112222",
        )
        storage.save_lead(
            client_id=cid,
            caller_name=f"Buyer {idx}",
            caller_phone=f"+9198000{idx:05d}",
            budget_min_inr=1000000,
            budget_max_inr=2000000,
            preferred_locations=["Gachibowli"],
            asset_category="apartment",
            acquisition_timeline="3-6 months",
            qualification_status="nurture",
            call_session_id=c.id,
        )

    # Oldest lead beyond LIMIT 100 must still be reachable and updatable
    patch = owner.patch(
        f"/api/v1/leads/{oldest_lead.id}",
        json={"caller_name": "Updated Oldest Caller"},
    )
    assert patch.status_code == 200, patch.text
    assert patch.json()["caller_name"] == "Updated Oldest Caller"

    # DPDP export and erase must include oldest caller beyond 100
    exp = owner.get(f"/api/v1/clients/{cid}/dpdp/export", params={"phone": "+919848099900"})
    assert exp.status_code == 200
    assert len(exp.json()["calls"]) == 1
    assert len(exp.json()["leads"]) == 1

    erase = owner.post(f"/api/v1/clients/{cid}/dpdp/erase", json={"phone": "+919848099900"})
    assert erase.status_code == 200
    assert erase.json()["calls_anonymized"] == 1
    assert erase.json()["leads_anonymized"] == 1


def test_account_mobile_change_commits_only_latest_verified_number(tmp_path: Path) -> None:
    shutil.copytree("configs/clients", tmp_path / "clients")
    _clear_caches()
    settings = _base_settings(tmp_path, messaging_provider="dry_run", otp_provider="dry_run")
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    client = TestClient(app)
    original, first, replacement = "+919848077711", "+919848077712", "+919848077713"
    _signup_verified_owner(client, email="mobile@theta.in", phone=original, agency="Theta Mobile")

    endpoint = "/api/v1/auth/account"
    assert client.patch(endpoint, json={"phone": replacement}).status_code == 422
    # A legacy client may still echo the saved number when updating the name.
    assert client.patch(endpoint, json={"full_name": "Updated Owner", "phone": original}).status_code == 200
    send = "/api/v1/auth/mobile/send-otp"
    verify = "/api/v1/auth/mobile/verify-otp"
    old_challenge = client.post(send, json={"phone": first})
    latest_challenge = client.post(send, json={"phone": replacement})
    assert old_challenge.status_code == latest_challenge.status_code == 200
    before = client.get("/api/v1/auth/me").json()["user"]
    assert before["phone"] == original
    assert before["phone_verified"] is True

    old_code = old_challenge.json()["dev_otp_preview"]
    new_code = latest_challenge.json()["dev_otp_preview"]
    assert client.post(verify, json={"phone": first, "otp": old_code}).status_code == 400
    assert client.patch(endpoint, json={"full_name": "Name While Pending"}).status_code == 200
    assert client.get("/api/v1/auth/me").json()["user"]["phone"] == original

    confirmed = client.post(verify, json={"phone": replacement, "otp": new_code})
    assert confirmed.status_code == 200
    assert confirmed.json()["user"]["phone"] == replacement
    assert confirmed.json()["user"]["phone_verified"] is True
    assert confirmed.json()["user"]["full_name"] == "Name While Pending"
    assert client.post(verify, json={"otp": old_code}).status_code == 400
    assert client.post(verify, json={"otp": new_code}).status_code == 400


def test_password_change_revokes_other_sessions_and_network_hardening(tmp_path: Path) -> None:
    shutil.copytree("configs/clients", tmp_path / "clients")
    _clear_caches()
    settings = _base_settings(
        tmp_path,
        plivo_auth_token="plivo_secret_tok",
        exotel_api_token="exotel_secret_tok",
    )
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings

    s1 = TestClient(app)
    cid = _signup_verified_owner(
        s1, email="pw@theta.in", phone="+919848077701", agency="Theta Realty", password="OldPassword#123"
    )
    s2 = TestClient(app)
    assert s2.post(
        "/api/v1/auth/login",
        json={"email": "pw@theta.in", "password": "OldPassword#123"},
    ).status_code == 200

    # Changing password on s1 must revoke s2's active session
    upd = s1.patch(
        "/api/v1/auth/account",
        json={"current_password": "OldPassword#123", "new_password": "NewPassword#456"},
    )
    assert upd.status_code == 200
    assert s2.get("/api/v1/auth/me").json()["authenticated"] is False
    assert s1.get("/api/v1/auth/me").json()["authenticated"] is True

    # Unauthenticated /slots must not expose calendar_id or connected_email
    slots = TestClient(app).get(f"/api/v1/clients/{cid}/slots")
    assert slots.status_code == 200
    assert slots.json()["google_sync"]["calendar_id"] == ""
    assert slots.json()["google_sync"]["connected_email"] == ""

    # CSRF blocks Sec-Fetch-Site: cross-site even when Origin/Referer stripped
    csrf = s1.post(
        f"/api/v1/clients/{cid}/bookings",
        headers={"Sec-Fetch-Site": "cross-site"},
        json={"caller_name": "X", "caller_phone": "+919848000000", "project_name": "Y", "scheduled_start": (datetime.now(UTC) + timedelta(days=1)).isoformat()},
    )
    assert csrf.status_code == 403

    # Rightmost X-Forwarded-For IP is used when trusting proxy headers
    class _FakeReq:
        def __init__(self) -> None:
            self.headers = {"X-Forwarded-For": "1.2.3.4, 198.51.100.22"}
            self.client = type("C", (), {"host": "10.0.0.1"})()

    assert get_client_ip(_FakeReq(), trust_proxy_headers=True) == "198.51.100.22"
