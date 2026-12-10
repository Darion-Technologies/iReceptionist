"""Sprint 2 infrastructure, observability, CSRF, pooling, and live PostgreSQL RLS tests."""

from __future__ import annotations

import json
import logging
import shutil
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from ireceptionist.api.app import create_app
from ireceptionist.api.rate_limit import SlidingWindowRateLimiter
from ireceptionist.config import (
    ClientConfigNotFoundError,
    DuplicateDIDError,
    list_client_configs,
    load_client_config,
    resolve_client_by_did,
    save_client_config,
)
from ireceptionist.integrations.auth_storage import AuthStorage
from ireceptionist.integrations.billing_storage import BillingStorage
from ireceptionist.integrations.pg_pool import close_all_pg_pools, pg_connection
from ireceptionist.integrations.storage import CallStorage
from ireceptionist.integrations.support_storage import SupportStorage
from ireceptionist.observability import (
    JsonLogFormatter,
    correlation_id_ctx,
    redact_sensitive_text,
)
from ireceptionist.settings import (
    AppSettings,
    get_settings,
    resolve_runtime_storage_args,
)


def _isolated_settings(tmp_path: Path, *, database_url: str = "") -> AppSettings:
    configs_dir = tmp_path / "clients"
    configs_dir.mkdir(parents=True, exist_ok=True)
    src = Path("configs/clients/darion_demo_realty.yaml")
    if src.is_file():
        shutil.copy(src, configs_dir / "darion_demo_realty.yaml")
    return AppSettings(
        _env_file=None,
        app_env="test",
        auth_mode="enforced",
        auth_session_secret="sprint2-super-secret-key-at-least-32-chars",
        active_client_id="darion_demo_realty",
        client_configs_dir=configs_dir,
        database_url=database_url,
    )


def test_livez_readyz_request_id_and_csrf_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _isolated_settings(tmp_path)
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: cfg
    client = TestClient(app)

    live = client.get("/livez")
    assert live.status_code == 200
    assert live.json() == {"status": "alive"}
    assert len(live.headers.get("X-Request-ID", "")) >= 16

    ready = client.get("/readyz", headers={"X-Request-ID": "req-custom-123"})
    assert ready.status_code == 200
    assert ready.headers["X-Request-ID"] == "req-custom-123"
    assert ready.json()["status"] == "ready"
    assert ready.json()["tenants"] >= 1

    app_mod = sys.modules["ireceptionist.api.app"]
    monkeypatch.setattr(app_mod, "check_pg_health", lambda _url: False)
    cfg_pg = cfg.model_copy(update={"database_url": "postgresql://user:pass@127.0.0.1:5432/db"})
    app.dependency_overrides[get_settings] = lambda: cfg_pg
    unready = client.get("/readyz")
    assert unready.status_code == 503
    assert unready.json()["database"] == "unreachable"

    # Reset settings for CSRF checks
    app.dependency_overrides[get_settings] = lambda: cfg

    # Cross-origin POST carrying session cookie must be rejected by CSRF origin middleware
    cross = client.post(
        "/api/v1/auth/logout",
        headers={
            "Origin": "https://evil.example",
            "Cookie": f"{cfg.auth_cookie_name}=dummy-session-token",
        },
    )
    assert cross.status_code == 403
    assert "CSRF" in cross.json()["detail"]

    # Same-origin POST with session cookie must succeed
    same = client.post(
        "/api/v1/auth/logout",
        headers={
            "Origin": "http://testserver",
            "Cookie": f"{cfg.auth_cookie_name}=dummy-session-token",
        },
    )
    assert same.status_code == 200

    # Local Vite dev origin is allowed in development mode even when proxied to 127.0.0.1:8000
    from ireceptionist.api.auth_routes import get_auth_storage
    from ireceptionist.integrations.auth_storage import AuthStorage

    dev_cfg = cfg.model_copy(update={"app_env": "development"})
    app.dependency_overrides[get_settings] = lambda: dev_cfg
    app.dependency_overrides[get_auth_storage] = lambda: AuthStorage()
    vite_dev = client.post(
        "/api/v1/auth/logout",
        headers={
            "Origin": "http://localhost:5173",
            "Host": "127.0.0.1:8000",
            "Cookie": f"{cfg.auth_cookie_name}=dummy-session-token",
        },
    )
    assert vite_dev.status_code == 200
    app.dependency_overrides.pop(get_auth_storage, None)
    app.dependency_overrides[get_settings] = lambda: cfg

    # Server-to-server webhook POST without session cookie is not blocked by CSRF cookie guard
    webhook = client.post(
        "/api/v1/billing/webhooks/cashfree",
        headers={"Origin": "https://api.cashfree.com"},
        content=b"{}",
    )
    assert webhook.status_code != 403 or "CSRF" not in webhook.text


def test_observability_secret_redaction_and_json_logs() -> None:
    sample = (
        "Failed connecting to postgresql://irecep_user:SuperSecretPass!@10.0.0.5:5432/db "
        "with Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig "
        "and cashfree_secret_key=cfsk_live_secret999"
    )
    redacted = redact_sensitive_text(sample)
    assert "SuperSecretPass!" not in redacted
    assert "eyJhbGciOiJIUzI1NiJ9" not in redacted
    assert "cfsk_live_secret999" not in redacted
    assert "postgresql://irecep_user:***@10.0.0.5:5432/db" in redacted

    tok = correlation_id_ctx.set("corr-xyz-42")
    try:
        formatter = JsonLogFormatter()
        record = logging.LogRecord(
            name="ireceptionist.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="secret password=%s",
            args=("hunter2",),
            exc_info=None,
        )
        rendered = json.loads(formatter.format(record))
        assert rendered["correlation_id"] == "corr-xyz-42"
        assert "hunter2" not in rendered["message"]
        assert rendered["level"] == "INFO"
    finally:
        correlation_id_ctx.reset(tok)


def test_memory_rate_limiter_enforces_limit() -> None:
    limiter = SlidingWindowRateLimiter()
    assert limiter.check("k1", limit=2, window_seconds=60) == (True, 0)
    assert limiter.check("k1", limit=2, window_seconds=60) == (True, 0)
    allowed, retry = limiter.check("k1", limit=2, window_seconds=60)
    assert allowed is False
    assert retry >= 1


def _live_postgres_url() -> str:
    dsn = get_settings().database_url.strip()
    if not dsn.startswith(("postgresql://", "postgres://")):
        return ""
    return dsn


def test_live_postgres_rls_pooling_tenant_registry_and_rate_limits(tmp_path: Path) -> None:
    dsn = _live_postgres_url()
    if not dsn:
        pytest.skip("DATABASE_URL is not configured for live PostgreSQL integration test.")

    tag = uuid4().hex[:8]
    tenant_a = f"rls_alpha_{tag}"
    tenant_b = f"rls_beta_{tag}"
    did_a = f"+919911{tag[:4]}01"[-13:]
    # Ensure >=10 valid digits for DID normalization
    num_suffix = str(int(tag[:6], 16) % 900000 + 100000)
    did_a = f"+9198{num_suffix}01"
    did_b = f"+9198{num_suffix}02"
    rate_key = f"s2:rate:{tag}"
    test_email = f"s2_{tag}@darion.example"

    storage = CallStorage(database_url=dsn)
    auth = AuthStorage(database_url=dsn)
    billing = BillingStorage(database_url=dsn)
    support = SupportStorage(database_url=dsn)
    limiter = SlidingWindowRateLimiter()

    session_a_id = ""
    session_b_id = ""
    user_id = ""

    try:
        # 1. Tenant registry in DB + unique normalized DID index enforcement
        base_cfg = load_client_config("darion_demo_realty", Path("configs/clients"))
        cfg_a = base_cfg.model_copy(
            update={
                "client_id": tenant_a,
                "agency": base_cfg.agency.model_copy(update={"name": f"Alpha {tag}"}),
                "integrations": base_cfg.integrations.model_copy(update={"telephony_did": did_a}),
            }
        )
        cfg_b = base_cfg.model_copy(
            update={
                "client_id": tenant_b,
                "agency": base_cfg.agency.model_copy(update={"name": f"Beta {tag}"}),
                "integrations": base_cfg.integrations.model_copy(update={"telephony_did": did_b}),
            }
        )
        empty_dir = tmp_path / "empty_tenants"
        save_client_config(cfg_a, empty_dir, database_url=dsn)
        save_client_config(cfg_b, empty_dir, database_url=dsn)

        loaded_a = load_client_config(tenant_a, empty_dir, database_url=dsn)
        assert loaded_a.client_id == tenant_a
        resolved = resolve_client_by_did(did_b, empty_dir, allow_fallback=False, database_url=dsn)
        assert resolved.client_id == tenant_b
        assert any(c.client_id == tenant_a for c in list_client_configs(empty_dir, database_url=dsn))

        # Colliding DID must hit DB Partial Unique Index and raise DuplicateDIDError
        colliding = cfg_b.model_copy(update={"integrations": cfg_b.integrations.model_copy(update={"telephony_did": did_a})})
        with pytest.raises(DuplicateDIDError):
            save_client_config(colliding, empty_dir, database_url=dsn)

        # 2. Pooled CRUD across CallStorage, AuthStorage, BillingStorage, SupportStorage
        cs_a = storage.create_call_session(
            client_id=tenant_a,
            room_name=f"room-a-{tag}",
            caller_number="+919800000001",
            called_did=did_a,
        )
        cs_b = storage.create_call_session(
            client_id=tenant_b,
            room_name=f"room-b-{tag}",
            caller_number="+919800000002",
            called_did=did_b,
        )
        session_a_id = cs_a.id
        session_b_id = cs_b.id

        lead_a = storage.save_lead(
            client_id=tenant_a,
            caller_name="Alpha Buyer",
            caller_phone="+919800000001",
            budget_min_inr=12_000_000,
            budget_max_inr=15_000_000,
            preferred_locations=["Kokapet"],
            asset_category="villa",
            acquisition_timeline="1-3 months",
            qualification_status="qualified",
            call_session_id=session_a_id,
        )
        start = datetime.now(UTC) + timedelta(days=2)
        storage.reserve_booking(
            client_id=tenant_a,
            project_name="Alpha Villas",
            scheduled_start=start,
            scheduled_end=start + timedelta(minutes=45),
            lead_id=lead_a.id,
            call_session_id=session_a_id,
        )
        user = auth.create_user(email=test_email, password="StrongPassword123", full_name="RLS Tester")
        user_id = user.id
        auth.upsert_membership(user_id=user_id, client_id=tenant_a, role="client_owner")
        billing.get_or_create_subscription(tenant_a)
        billing.create_invoice(client_id=tenant_a, subtotal_inr=4999.0, status="issued")
        support.create_ticket(
            client_id=tenant_a,
            created_by_user_id=user_id,
            category="billing",
            priority="p2",
            subject=f"Check {tag}",
            description="Pooled RLS verification",
        )

        # 3. Verify PostgreSQL FORCE ROW LEVEL SECURITY using least-privilege `irecep_app` role
        with pg_connection(dsn, tenant_id=tenant_a) as conn, conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_roles WHERE rolname = 'irecep_app'")
            has_app_role = cur.fetchone() is not None
            if has_app_role:
                cur.execute("SET LOCAL ROLE irecep_app")
                cur.execute("SELECT client_id FROM call_sessions WHERE id IN (%s::uuid, %s::uuid)", (session_a_id, session_b_id))
                visible = [r[0] for r in cur.fetchall()]
                assert visible == [tenant_a]

                # Attempting to insert a row belonging to tenant_b while scoped to tenant_a must fail RLS WITH CHECK
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    cur.execute(
                        "INSERT INTO support_tickets (client_id, category, priority, subject, description) VALUES (%s, 'other', 'p3', 'x', 'y')",
                        (tenant_b,),
                    )
                conn.rollback()

        # 4. Atomic PostgreSQL rate limiter
        assert limiter.check(rate_key, limit=2, window_seconds=60, database_url=dsn) == (True, 0)
        assert limiter.check(rate_key, limit=2, window_seconds=60, database_url=dsn) == (True, 0)
        blocked, retry_after = limiter.check(rate_key, limit=2, window_seconds=60, database_url=dsn)
        assert blocked is False
        assert retry_after >= 1
    finally:
        with pg_connection(dsn, tenant_id="*") as conn, conn.cursor() as cur:
            for tbl in (
                "support_tickets",
                "invoices",
                "usage_ledger",
                "billing_alerts",
                "tenant_subscriptions",
                "client_memberships",
                "site_visit_bookings",
                "qualified_leads",
                "call_sessions",
                "tenants",
            ):
                cur.execute(f"DELETE FROM {tbl} WHERE client_id IN (%s, %s)", (tenant_a, tenant_b))
            if user_id:
                cur.execute("DELETE FROM users WHERE id = %s::uuid", (user_id,))
            cur.execute("DELETE FROM rate_limit_buckets WHERE bucket_key = %s", (rate_key,))
            conn.commit()
        close_all_pg_pools()


def test_postgresql_required_outside_test_env_and_db_source_of_truth(tmp_path: Path) -> None:
    dev_no_db = AppSettings(_env_file=None, app_env="development", database_url="")
    with pytest.raises(RuntimeError, match="PostgreSQL DATABASE_URL is required"):
        resolve_runtime_storage_args(dev_no_db)

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: dev_no_db
    client = TestClient(app)
    res = client.get("/readyz")
    assert res.status_code == 503
    assert res.json() == {"status": "not_ready", "database": "postgresql_required"}

    dsn = _live_postgres_url()
    if dsn:
        # Even when YAML exists on disk, missing DB tenant must fail closed instead of falling back to disk
        configs_dir = tmp_path / "clients"
        configs_dir.mkdir(parents=True, exist_ok=True)
        base = load_client_config("darion_demo_realty", Path("configs/clients"))
        disk_only = base.model_copy(update={"client_id": f"yaml_only_{uuid4().hex[:6]}"})
        save_client_config(disk_only, configs_dir)
        with pytest.raises(ClientConfigNotFoundError):
            load_client_config(disk_only.client_id, configs_dir, database_url=dsn)
        assert all(
            c.client_id != disk_only.client_id
            for c in list_client_configs(configs_dir, database_url=dsn)
        )
        close_all_pg_pools()
