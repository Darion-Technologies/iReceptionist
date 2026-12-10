"""Tests for Admin Finance, API Subscriptions, Monthly Budgets, and Client Dashboard Isolation."""

from __future__ import annotations

import shutil
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from ireceptionist.api.app import create_app, get_storage
from ireceptionist.api.auth_routes import get_auth_storage
from ireceptionist.api.billing_routes import get_billing_storage
from ireceptionist.api.operations_routes import get_operations_storage
from ireceptionist.api.support_routes import get_support_storage
from ireceptionist.integrations import CallStorage
from ireceptionist.integrations.auth_storage import AuthStorage
from ireceptionist.integrations.billing_storage import BillingStorage
from ireceptionist.integrations.support_storage import SupportStorage
from ireceptionist.operations import OperationsStorage
from ireceptionist.settings import AppSettings, get_settings


def _setup_app(tmp_path: Path, *, auth_mode: str = "enforced") -> tuple[TestClient, BillingStorage, AuthStorage]:
    configs_dir = tmp_path / "clients"
    configs_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(
        Path("configs/clients/darion_demo_realty.yaml"),
        configs_dir / "darion_demo_realty.yaml",
    )
    second_cfg = Path("configs/clients/darion_demo_realty.yaml").read_text(encoding="utf-8")
    second_cfg = second_cfg.replace("darion_demo_realty", "careplus_clinic").replace(
        "Darion Realty Advisory", "CarePlus Clinic"
    )
    (configs_dir / "careplus_clinic.yaml").write_text(second_cfg, encoding="utf-8")

    cfg = AppSettings(
        _env_file=None,
        app_env="test",
        auth_mode=auth_mode,
        auth_session_secret="test-secret-key-for-finance",
        active_client_id="darion_demo_realty",
        client_configs_dir=configs_dir,
        database_url="",
    )
    db_file = str(tmp_path / "finance.db")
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
    return TestClient(app), billing_store, auth_store


def test_admin_finance_api_subscriptions_budgets_and_client_isolation(tmp_path: Path) -> None:
    client, billing_store, auth_store = _setup_app(tmp_path, auth_mode="enforced")

    # Create a regular client user belonging only to darion_demo_realty
    client_user = auth_store.create_user(
        email="owner@realty.in",
        full_name="Realty Owner",
        password="Password#123",
        phone="+919800000001",
        global_role="user",
        phone_verified=True,
    )
    auth_store.upsert_membership(user_id=client_user.id, client_id="darion_demo_realty", role="client_owner")
    user_token, _ = auth_store.create_session(user_id=client_user.id)

    # Create superadmin user
    admin_user = auth_store.create_user(
        email="admin@ireceptionist.in",
        full_name="Platform Superadmin",
        password="Password#123",
        phone="+919800000002",
        global_role="superadmin",
        phone_verified=True,
    )
    admin_token, _ = auth_store.create_session(user_id=admin_user.id)

    # 1. Client dashboard must hide other platform tenants and block admin finance routes
    client.cookies.set("irecep_session", user_token)
    dash = client.get("/api/v1/clients/darion_demo_realty/dashboard")
    assert dash.status_code == 200
    all_client_ids = [c["client_id"] for c in dash.json()["all_clients"]]
    assert all_client_ids == ["darion_demo_realty"]

    assert client.get("/api/v1/admin/finance").status_code == 403
    assert (
        client.post(
            "/api/v1/admin/api-subscriptions",
            json={"vendor_name": "Sarvam AI", "service_category": "tts"},
        ).status_code
        == 403
    )

    # 2. Superadmin manages API subscriptions (USD/annual FX conversion + INR prepaid low-credit alert)
    client.cookies.set("irecep_session", admin_token)
    sub1 = client.post(
        "/api/v1/admin/api-subscriptions",
        json={
            "vendor_name": "OpenAI",
            "service_category": "llm",
            "plan_name": "Scale Tier",
            "billing_cycle": "annual",
            "currency": "USD",
            "amount_original": 1200.0,
            "fx_rate_to_inr": 85.0,
            "credit_balance_inr": 1000.0,
            "low_credit_threshold_inr": 2500.0,
            "next_renewal_date": "2027-01-01",
            "auto_renew": True,
            "status": "active",
            "owner_email": "ops@ireceptionist.in",
        },
    )
    assert sub1.status_code == 201
    sub1_data = sub1.json()["subscription"]
    # 1200 * 85 / 12 = 8500.0 INR/mo
    assert sub1_data["monthly_equivalent_inr"] == 8500.0

    # Update subscription
    upd = client.put(
        f"/api/v1/admin/api-subscriptions/{sub1_data['id']}",
        json={
            "vendor_name": "OpenAI",
            "service_category": "llm",
            "plan_name": "Scale Tier",
            "billing_cycle": "monthly",
            "currency": "USD",
            "amount_original": 100.0,
            "fx_rate_to_inr": 85.0,
            "credit_balance_inr": 1000.0,
            "low_credit_threshold_inr": 2500.0,
            "next_renewal_date": "2027-01-01",
            "auto_renew": True,
            "status": "active",
            "owner_email": "ops@ireceptionist.in",
        },
    )
    assert upd.status_code == 200
    assert upd.json()["subscription"]["monthly_equivalent_inr"] == 8500.0

    # 3. Monthly budgets + cost entries + paid/issued invoices
    month = datetime.now(UTC).strftime("%Y-%m")
    today = datetime.now(UTC).date().isoformat()

    b_res = client.put(
        "/api/v1/admin/budgets",
        json={
            "budget_month": month,
            "cost_category": "llm",
            "budget_inr": 10000.0,
            "warn_threshold_pct": 80,
            "notes": "LLM cap",
        },
    )
    assert b_res.status_code == 200

    cost_res = client.post(
        "/api/v1/admin/costs",
        json={
            "client_id": "*",
            "cost_category": "llm",
            "provider_name": "OpenAI",
            "amount_inr": 8500.0,
            "cost_source": "invoice_reconciled",
            "period_start": today,
            "period_end": today,
            "external_reference": "INV-OAI-100",
        },
    )
    assert cost_res.status_code == 201
    cost_id = cost_res.json()["entry"]["id"]

    billing_store.update_subscription("darion_demo_realty", plan_code="growth", status="active")
    inv = billing_store.create_invoice(
        client_id="darion_demo_realty",
        period_start=today,
        period_end=today,
        subtotal_inr=12999.0,
        status="paid",
    )
    assert inv.status == "paid"

    fin = client.get(f"/api/v1/admin/finance?month={month}")
    assert fin.status_code == 200
    body = fin.json()
    assert body["summary"]["low_credit_alerts_count"] == 1
    assert body["summary"]["api_monthly_run_rate_inr"] == 8500.0
    assert body["summary"]["month_recorded_spend_inr"] == 8500.0
    assert body["summary"]["collected_month_inr"] == inv.total_inr
    assert body["summary"]["net_cashflow_month_inr"] == round(inv.total_inr - 8500.0, 2)

    llm_budget = body["budgets"][0]
    assert llm_budget["cost_category"] == "llm"
    assert llm_budget["actual_spend_inr"] == 8500.0
    assert llm_budget["committed_api_mrr_inr"] == 8500.0
    assert llm_budget["utilization_pct"] == 85.0
    assert llm_budget["status"] == "warning"

    # 4. Delete cost, budget, and API subscription
    assert client.delete(f"/api/v1/admin/costs/{cost_id}").status_code == 200
    assert client.delete(f"/api/v1/admin/budgets/{llm_budget['id']}").status_code == 200
    assert client.delete(f"/api/v1/admin/api-subscriptions/{sub1_data['id']}").status_code == 200

    fin_after = client.get(f"/api/v1/admin/finance?month={month}").json()
    assert fin_after["api_subscriptions"] == []
    assert fin_after["budgets"] == []
    assert fin_after["recent_costs"] == []
