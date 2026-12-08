"""Tests for Phase 18 (Unit Economics & Cost Ledger) and Phase 21 (BI Briefing)."""

from __future__ import annotations

import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from ireceptionist.api.app import create_app, get_storage
from ireceptionist.api.auth_routes import get_auth_storage
from ireceptionist.api.billing_routes import get_billing_storage
from ireceptionist.api.operations_routes import get_operations_storage
from ireceptionist.api.support_routes import get_support_storage
from ireceptionist.integrations import CallStorage
from ireceptionist.integrations.auth_storage import AuthStorage
from ireceptionist.integrations.billing_storage import BillingStorage
from ireceptionist.integrations.pg_pool import close_all_pg_pools, pg_connection
from ireceptionist.integrations.support_storage import SupportStorage
from ireceptionist.operations import OperationsStorage
from ireceptionist.settings import AppSettings, get_settings


def _econ_settings(tmp_path: Path) -> AppSettings:
    configs_dir = tmp_path / "clients"
    configs_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(
        Path("configs/clients/darion_demo_realty.yaml"),
        configs_dir / "darion_demo_realty.yaml",
    )
    return AppSettings(
        _env_file=None,
        app_env="test",
        auth_mode="open",
        active_client_id="darion_demo_realty",
        client_configs_dir=configs_dir,
        database_url="",
    )


def test_unit_economics_cost_reconciliation_alerts_and_bi_briefing(tmp_path: Path) -> None:
    cfg = _econ_settings(tmp_path)
    db_file = str(tmp_path / "econ_bi.db")
    call_store = CallStorage(sqlite_path=db_file)
    auth_store = AuthStorage(sqlite_path=db_file)
    billing_store = BillingStorage(sqlite_path=db_file)
    support_store = SupportStorage(sqlite_path=db_file)
    ops_store = OperationsStorage(sqlite_path=db_file)

    for fn in (
        get_storage,
        get_auth_storage,
        get_billing_storage,
        get_support_storage,
        get_operations_storage,
    ):
        fn.cache_clear()

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: cfg
    app.dependency_overrides[get_storage] = lambda: call_store
    app.dependency_overrides[get_auth_storage] = lambda: auth_store
    app.dependency_overrides[get_billing_storage] = lambda: billing_store
    app.dependency_overrides[get_support_storage] = lambda: support_store
    app.dependency_overrides[get_operations_storage] = lambda: ops_store
    client = TestClient(app)

    cid = "darion_demo_realty"
    billing_store.update_subscription(cid, plan_code="starter", status="active")  # ₹4,999 MRR
    billing_store.record_call_duration(client_id=cid, call_session_id="call-econ-1", duration_seconds=600)

    c1 = call_store.create_call_session(
        client_id=cid, room_name="econ-missed", caller_number="+919800001111"
    )
    call_store.complete_call_session(c1.id, status="missed")
    lead = call_store.save_lead(
        client_id=cid,
        caller_name="Ananya Prospect",
        caller_phone="+919800002222",
        budget_min_inr=7_500_000,
        budget_max_inr=9_500_000,
        preferred_locations=["Kokapet"],
        asset_category="villa",
        acquisition_timeline="1-3 months",
        qualification_status="nurture",
    )
    start = datetime.now(UTC) + timedelta(days=2)
    call_store.reserve_booking(
        client_id=cid,
        project_name="Kokapet Reserve",
        scheduled_start=start,
        scheduled_end=start + timedelta(minutes=45),
        confirmation_status="cancelled",
        lead_id=lead.id,
    )

    # Before invoice reconciliation, unit economics uses rate_card_estimate
    econ_est = client.get(f"/api/v1/clients/{cid}/unit-economics")
    assert econ_est.status_code == 200
    assert econ_est.json()["cost_basis"] == "rate_card_estimate"
    assert econ_est.json()["mrr_inr"] == 4999.0
    assert econ_est.json()["unit_costs"]["cost_per_verified_outcome_inr"] is None

    # Recording actual reconciled provider invoices switches basis to invoice_reconciled & triggers margin alert when < 65%
    today = datetime.now(UTC).date().isoformat()
    cost1 = client.post(
        "/api/v1/admin/costs",
        json={
            "client_id": cid,
            "cost_category": "stt",
            "provider_name": "Sarvam AI",
            "amount_inr": 2500.0,
            "cost_source": "invoice_reconciled",
            "period_start": today,
            "period_end": today,
            "external_reference": "INV-SARVAM-001",
            "idempotency_key": "cost-dedup-1",
        },
    )
    assert cost1.status_code == 201 and cost1.json()["created"] is True
    cost_dup = client.post(
        "/api/v1/admin/costs",
        json={
            "client_id": cid,
            "cost_category": "stt",
            "provider_name": "Sarvam AI",
            "amount_inr": 2500.0,
            "cost_source": "invoice_reconciled",
            "period_start": today,
            "period_end": today,
            "external_reference": "INV-SARVAM-001",
            "idempotency_key": "cost-dedup-1",
        },
    )
    assert cost_dup.json()["created"] is False

    econ_rec = client.get(f"/api/v1/clients/{cid}/unit-economics").json()
    assert econ_rec["cost_basis"] == "invoice_reconciled"
    assert econ_rec["reconciled_cogs_inr"] == 2500.0
    assert econ_rec["gross_margin_pct"] == 50.0
    assert any("below 65% target" in a for a in econ_rec["cost_alerts"])

    admin_econ = client.get("/api/v1/admin/unit-economics").json()
    assert admin_econ["totals"]["weekly_revenue_target_inr"] == 50000.0
    assert admin_econ["totals"]["tenants_with_cost_alerts"] >= 1

    # BI briefing separates missed calls & cancelled bookings with evidence IDs, and 0 verified financial impact
    bi = client.get(f"/api/v1/clients/{cid}/bi").json()
    assert bi["metrics"]["missed_calls"] == 1
    assert bi["metrics"]["appointments_cancelled"] == 1
    assert bi["metrics"]["verified_financial_impact_inr"] == 0.0
    assert len(bi["briefing"]) >= 2
    assert any(c1.id in item["evidence_ids"] for item in bi["briefing"])


def test_live_postgres_007_provider_costs_rls() -> None:
    dsn = get_settings().database_url.strip()
    if not dsn.startswith(("postgresql://", "postgres://")):
        pytest.skip("DATABASE_URL is not configured for live PostgreSQL 007 test.")

    tag = uuid4().hex[:8]
    tenant_a = f"cost_a_{tag}"
    tenant_b = f"cost_b_{tag}"
    billing = BillingStorage(database_url=dsn)
    today = datetime.now(UTC).date().isoformat()

    try:
        ca, _ = billing.record_provider_cost(
            client_id=tenant_a,
            cost_category="llm",
            provider_name="Groq",
            amount_inr=120.5,
            period_start=today,
            period_end=today,
            idempotency_key=f"cost-a-{tag}",
        )
        cb, _ = billing.record_provider_cost(
            client_id=tenant_b,
            cost_category="llm",
            provider_name="Groq",
            amount_inr=220.0,
            period_start=today,
            period_end=today,
            idempotency_key=f"cost-b-{tag}",
        )

        with pg_connection(dsn, tenant_id=tenant_a) as conn, conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_roles WHERE rolname = 'irecep_app'")
            if cur.fetchone() is not None:
                cur.execute("SET LOCAL ROLE irecep_app")
                cur.execute(
                    "SELECT id::text FROM provider_cost_entries WHERE id IN (%s::uuid, %s::uuid)",
                    (ca.id, cb.id),
                )
                assert [r[0] for r in cur.fetchall()] == [ca.id]
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    cur.execute(
                        """
                        INSERT INTO provider_cost_entries (
                            client_id, cost_category, amount_inr, period_start, period_end, idempotency_key
                        ) VALUES (%s, 'sms', 10.0, %s::date, %s::date, %s)
                        """,
                        (tenant_b, today, today, f"forged-{tag}"),
                    )
                conn.rollback()
    finally:
        with pg_connection(dsn, tenant_id="*") as conn, conn.cursor() as cur:
            cur.execute(
                "DELETE FROM provider_cost_entries WHERE client_id IN (%s, %s)",
                (tenant_a, tenant_b),
            )
            conn.commit()
        close_all_pg_pools()
