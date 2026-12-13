"""Tests for Cashfree Payment Gateway orders, Base64 HMAC webhooks, Direct UPI, and GST invoicing."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ireceptionist.api.app import create_app
from ireceptionist.api.auth_routes import get_auth_storage
from ireceptionist.api.billing_routes import (
    get_billing_storage,
    meter_booking_notifications,
)
from ireceptionist.integrations.billing_storage import BillingStorage
from ireceptionist.integrations.cashfree_client import (
    build_cashfree_checkout_redirect_url,
    build_cashfree_return_url,
    create_cashfree_order,
    verify_cashfree_signature,
)
from ireceptionist.release_gates import evaluate_release_gates
from ireceptionist.settings import AppSettings, get_settings


def _cf_sign(secret: str, timestamp: str, body_bytes: bytes) -> str:
    digest = hmac.new(
        secret.encode("utf-8"),
        timestamp.encode("utf-8") + body_bytes,
        hashlib.sha256,
    ).digest()
    return base64.b64encode(digest).decode("utf-8")


def test_cashfree_checkout_webhook_and_gst_invoice(tmp_path: Path) -> None:
    shutil.copytree("configs/clients", tmp_path / "clients")
    get_auth_storage.cache_clear()
    get_billing_storage.cache_clear()

    secret_key = "cfsk_test_webhook_secret_99"
    settings = AppSettings(
        _env_file=None,
        app_env="test",
        auth_mode="enforced",
        client_configs_dir=tmp_path / "clients",
        cashfree_app_id="",
        cashfree_secret_key=secret_key,
        merchant_upi_id="",
        supplier_legal_name="Darion Group Technologies Pvt Ltd",
        supplier_gstin="36AABCD1234E1Z5",
        supplier_state_code="36",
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
            "full_name": "Meenakshi Infra",
            "email": "finance@meenakshiinfra.in",
            "phone": "+919848077889",
            "password": "InfraPassword#2026",
            "agency_name": "Meenakshi Infra",
            "vertical": "real_estate",
            "city": "Hyderabad",
        },
    )
    assert signup.status_code == 201
    cid = signup.json()["client_id"]
    assert (
        owner.post(
            "/api/v1/auth/mobile/verify-otp",
            json={"otp": signup.json()["dev_otp_preview"]},
        ).status_code
        == 200
    )

    # Set Telangana GSTIN so invoice renders CGST 9% + SGST 9%
    owner.put(
        f"/api/v1/clients/{cid}/subscription",
        json={
            "plan_code": "growth",
            "billing_cycle": "monthly",
            "gstin": "36AABCM9999R1Z1",
            "billing_email": "finance@meenakshiinfra.in",
        },
    )

    # Start sandbox Cashfree checkout -> activates & creates GST invoice
    chk = owner.post(
        f"/api/v1/clients/{cid}/billing/checkout",
        json={"plan_code": "growth", "billing_cycle": "monthly"},
    )
    assert chk.status_code == 200
    chk_body = chk.json()
    assert chk_body["mode"] == "sandbox"
    order_id = chk_body["order_id"]
    inv = chk_body["invoice"]
    assert inv["subtotal_inr"] == 12999.0
    assert inv["gst_inr"] == round(12999.0 * 0.18, 2)
    assert inv["total_inr"] == round(12999.0 * 1.18, 2)
    assert inv["status"] == "issued"
    assert inv["cashfree_order_id"] == order_id

    # Printable GST tax invoice HTML shows CGST + SGST (same state 36)
    receipt = owner.get(f"/api/v1/invoices/{inv['id']}/receipt")
    assert receipt.status_code == 200
    assert "CGST @ 9%" in receipt.text
    assert "SGST @ 9%" in receipt.text
    assert inv["invoice_number"] in receipt.text

    # Unauthenticated user cannot view tenant's invoice receipt
    anon = TestClient(app)
    assert anon.get(f"/api/v1/invoices/{inv['id']}/receipt").status_code == 401

    # Webhook rejects missing timestamp or invalid signature with 401
    charged_payload = json.dumps(
        {
            "type": "PAYMENT_SUCCESS_WEBHOOK",
            "event_time": "2026-12-10T12:00:00+05:30",
            "data": {
                "order": {
                    "order_id": order_id,
                    "order_amount": inv["total_inr"],
                    "order_currency": "INR",
                    "order_tags": {"client_id": cid},
                },
                "payment": {
                    "cf_payment_id": "cf_pay_Test12345",
                    "payment_status": "SUCCESS",
                    "payment_amount": inv["total_inr"],
                },
            },
        }
    ).encode("utf-8")
    assert (
        anon.post(
            "/api/v1/billing/webhooks/cashfree",
            content=charged_payload,
            headers={"x-webhook-signature": "invalid", "x-webhook-timestamp": "1733830000000"},
        ).status_code
        == 401
    )
    # Missing timestamp fails signature check even if body HMAC matches without timestamp
    assert (
        verify_cashfree_signature(
            raw_body=charged_payload,
            timestamp="",
            signature="abc",
            secret_key=secret_key,
        )
        is False
    )

    # Valid Cashfree webhook marks invoice PAID and keeps subscription ACTIVE
    import time

    ts = str(int(time.time() * 1000))
    good_sig = _cf_sign(secret_key, ts, charged_payload)
    good_wh = anon.post(
        "/api/v1/billing/webhooks/cashfree",
        content=charged_payload,
        headers={
            "x-webhook-signature": good_sig,
            "x-webhook-timestamp": ts,
            "x-idempotency-key": "cf_idem_1",
        },
    )
    assert good_wh.status_code == 200

    inv_list = owner.get(f"/api/v1/clients/{cid}/invoices").json()["invoices"]
    assert inv_list[0]["status"] == "paid"
    assert inv_list[0]["cashfree_payment_id"] == "cf_pay_Test12345"

    # SUBSCRIPTION_STATUS_CHANGED ON_HOLD triggers graceful inbound failover
    halted_payload = json.dumps(
        {
            "type": "SUBSCRIPTION_STATUS_CHANGED",
            "data": {
                "subscription_details": {
                    "subscription_id": order_id,
                    "subscription_status": "ON_HOLD",
                }
            },
        }
    ).encode("utf-8")
    halted_ts = str(int(time.time() * 1000) + 5000)
    halted_sig = _cf_sign(secret_key, halted_ts, halted_payload)
    assert (
        anon.post(
            "/api/v1/billing/webhooks/cashfree",
            content=halted_payload,
            headers={"x-webhook-signature": halted_sig, "x-webhook-timestamp": halted_ts},
        ).status_code
        == 200
    )
    usage_after_halt = owner.get(f"/api/v1/clients/{cid}/usage").json()
    assert usage_after_halt["subscription"]["status"] == "paused"
    assert usage_after_halt["usage"]["should_failover"] is True


def test_annual_billing_cycle_and_production_sandbox_block(tmp_path: Path) -> None:
    db_file = tmp_path / "billing_phase3.db"
    billing = BillingStorage(sqlite_path=str(db_file))
    sub = billing.update_subscription("t1", plan_code="starter", billing_cycle="annual")
    assert (sub.current_period_end - sub.current_period_start).days == 365
    summary = billing.get_client_usage_summary("t1")
    assert summary["subscription"]["monthly_price_inr"] == 3999
    assert summary["subscription"]["cycle_price_inr"] == 3999 * 12

    inv1 = billing.create_invoice(client_id="t1", subtotal_inr=summary["subscription"]["cycle_price_inr"])
    inv2 = billing.create_invoice(client_id="t1", subtotal_inr=1000.0)
    assert inv1.invoice_number != inv2.invoice_number

    # Dry-run notifications are NOT metered in production
    meter_booking_notifications(
        billing,
        client_id="t1",
        booking_id="bk-prod-dry",
        whatsapp_sent=True,
        sms_sent=True,
        provider="dry_run",
        app_env="production",
    )
    assert billing.get_client_usage_summary("t1")["usage"]["notifications_used"] == 0

    # Production blocks Cashfree sandbox auto-activation
    prod_settings = AppSettings(
        _env_file=None,
        app_env="production",
        auth_mode="enforced",
        auth_session_secret="prod-secret",
        database_url="postgresql://localhost/test",
    )
    with pytest.raises(RuntimeError, match="not configured in production"):
        asyncio.run(
            create_cashfree_order(
                client_id="t1",
                plan_code="starter",
                billing_cycle="monthly",
                amount_inr=4999.0,
                customer_email="a@b.in",
                customer_phone="+919848011223",
                customer_name="Test Agency",
                invoice_id="inv_1",
                settings=prod_settings,
            )
        )


def test_live_cashfree_blocks_unpaid_plan_upgrade_until_verified(tmp_path: Path, monkeypatch) -> None:
    shutil.copytree("configs/clients", tmp_path / "clients")
    get_auth_storage.cache_clear()
    get_billing_storage.cache_clear()

    secret_key = "cfsk_live_secret_123"
    settings = AppSettings(
        _env_file=None,
        app_env="test",
        auth_mode="enforced",
        client_configs_dir=tmp_path / "clients",
        cashfree_app_id="cf_app_test_123",
        cashfree_secret_key=secret_key,
        cashfree_env="sandbox",
        supplier_gstin="36AABCD1234E1Z5",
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
            "full_name": "Apex Realty",
            "email": "billing@apexrealty.in",
            "phone": "+919848011223",
            "password": "ApexPassword#2026",
            "agency_name": "Apex Realty",
            "vertical": "real_estate",
            "city": "Hyderabad",
        },
    )
    assert signup.status_code == 201
    cid = signup.json()["client_id"]
    assert (
        owner.post(
            "/api/v1/auth/mobile/verify-otp",
            json={"otp": signup.json()["dev_otp_preview"]},
        ).status_code
        == 200
    )

    # Non-superadmin cannot upgrade plan_code or billing_cycle directly via PUT /subscription
    assert (
        owner.put(
            f"/api/v1/clients/{cid}/subscription",
            json={"plan_code": "enterprise"},
        ).status_code
        == 403
    )
    assert (
        owner.put(
            f"/api/v1/clients/{cid}/subscription",
            json={"billing_cycle": "annual"},
        ).status_code
        == 403
    )

    # Updating overage_policy / gstin / billing_email without changing plan/cycle succeeds
    allowed_meta = owner.put(
        f"/api/v1/clients/{cid}/subscription",
        json={"overage_policy": "failover_cap", "gstin": "36AABCA1234E1Z5"},
    )
    assert allowed_meta.status_code == 200
    assert allowed_meta.json()["subscription"]["plan_code"] == "growth"

    captured_amount: dict[str, float] = {}

    async def _fake_create_order(**kwargs):
        captured_amount["amount_inr"] = kwargs["amount_inr"]
        return {
            "mode": "cashfree",
            "order_id": "cf_live_ent_001",
            "cf_order_id": "99887766",
            "payment_session_id": "session_live_ent_001",
            "customer_id": f"cust_{cid}",
            "cashfree_env": "sandbox",
            "status": "ACTIVE",
            "detail": "Opening Cashfree secure payment checkout.",
        }

    monkeypatch.setattr(
        "ireceptionist.api.billing_routes.create_cashfree_order",
        _fake_create_order,
    )
    chk = owner.post(
        f"/api/v1/clients/{cid}/billing/checkout",
        json={"plan_code": "enterprise", "billing_cycle": "monthly"},
    )
    assert chk.status_code == 200
    assert chk.json()["mode"] == "cashfree"
    assert chk.json()["payment_session_id"] == "session_live_ent_001"
    # Verify rupees (NOT paise * 100) sent to Cashfree
    expected_total = round(29999.0 * 1.18, 2)
    assert captured_amount["amount_inr"] == expected_total
    # Plan must remain growth/trialing before verification
    assert chk.json()["summary"]["subscription"]["plan_code"] == "growth"
    assert chk.json()["summary"]["subscription"]["status"] == "trialing"

    # Server-side verify when Cashfree says ACTIVE does NOT upgrade plan
    async def _fake_fetch_unpaid(**kwargs):
        return {
            "order_id": "cf_live_ent_001",
            "cf_order_id": "99887766",
            "order_status": "ACTIVE",
            "order_amount": expected_total,
            "order_tags": {"client_id": cid, "plan_code": "enterprise", "billing_cycle": "monthly"},
            "cf_payment_id": "",
        }

    monkeypatch.setattr(
        "ireceptionist.api.billing_routes.fetch_cashfree_order",
        _fake_fetch_unpaid,
    )
    unpaid_verify = owner.post(
        f"/api/v1/clients/{cid}/billing/cashfree/verify",
        json={"order_id": "cf_live_ent_001"},
    )
    assert unpaid_verify.status_code == 200
    assert unpaid_verify.json()["verified"] is False
    assert unpaid_verify.json()["summary"]["subscription"]["plan_code"] == "growth"

    # Server-side verify when Cashfree returns PAID activates Enterprise & marks invoice PAID
    async def _fake_fetch_paid(**kwargs):
        return {
            "order_id": "cf_live_ent_001",
            "cf_order_id": "99887766",
            "order_status": "PAID",
            "order_amount": expected_total,
            "order_tags": {"client_id": cid, "plan_code": "enterprise", "billing_cycle": "monthly"},
            "cf_payment_id": "cf_pay_live_ent_999",
        }

    monkeypatch.setattr(
        "ireceptionist.api.billing_routes.fetch_cashfree_order",
        _fake_fetch_paid,
    )
    paid_verify = owner.post(
        f"/api/v1/clients/{cid}/billing/cashfree/verify",
        json={"order_id": "cf_live_ent_001"},
    )
    assert paid_verify.status_code == 200
    assert paid_verify.json()["verified"] is True

    after = owner.get(f"/api/v1/clients/{cid}/usage").json()
    assert after["subscription"]["plan_code"] == "enterprise"
    assert after["subscription"]["status"] == "active"
    assert after["subscription"]["included_voice_minutes"] == 4500

    invs = owner.get(f"/api/v1/clients/{cid}/invoices").json()["invoices"]
    assert len(invs) == 1
    assert invs[0]["status"] == "paid"
    assert invs[0]["subtotal_inr"] == 29999.0
    assert invs[0]["cashfree_payment_id"] == "cf_pay_live_ent_999"

    # Release Gate C marks cashfree_pg_ready=True
    gate_report = evaluate_release_gates(
        AppSettings(
            _env_file=None,
            app_env="production",
            auth_mode="enforced",
            auth_session_secret="super-strong-prod-secret-32chars!",
            cashfree_app_id="cf_app_prod",
            cashfree_secret_key="cfsk_prod_secret",
            database_url="",
        )
    )
    assert gate_report["gates"]["C"]["checks"]["billing_payment_ready"] is True
    assert gate_report["gates"]["C"]["payment_modes"]["cashfree_pg_ready"] is True


def test_direct_upi_qr_checkout_utr_submission_and_mark_paid_activation(tmp_path: Path) -> None:
    shutil.copytree("configs/clients", tmp_path / "clients")
    get_auth_storage.cache_clear()
    get_billing_storage.cache_clear()

    settings = AppSettings(
        _env_file=None,
        app_env="test",
        auth_mode="enforced",
        client_configs_dir=tmp_path / "clients",
        merchant_upi_id="darion@okaxis",
        merchant_upi_name="Darion Group Technologies",
        supplier_legal_name="Darion Group Technologies Pvt Ltd",
        supplier_gstin="36AABCD1234E1Z5",
        supplier_state_code="36",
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
            "full_name": "Kaveri Homes",
            "email": "accounts@kaverihomes.in",
            "phone": "+919848022334",
            "password": "KaveriPassword#2026",
            "agency_name": "Kaveri Homes",
            "vertical": "real_estate",
            "city": "Hyderabad",
        },
    )
    assert signup.status_code == 201
    cid = signup.json()["client_id"]
    assert (
        owner.post(
            "/api/v1/auth/mobile/verify-otp",
            json={"otp": signup.json()["dev_otp_preview"]},
        ).status_code
        == 200
    )

    assert (
        owner.put(
            f"/api/v1/clients/{cid}/subscription",
            json={"plan_code": "enterprise"},
        ).status_code
        == 403
    )

    chk = owner.post(
        f"/api/v1/clients/{cid}/billing/checkout",
        json={"plan_code": "enterprise", "billing_cycle": "monthly"},
    )
    assert chk.status_code == 200
    chk_body = chk.json()
    assert chk_body["mode"] == "direct_upi"
    assert chk_body["upi_uri"].startswith("upi://pay?")
    assert "pa=darion%40okaxis" in chk_body["upi_uri"]
    assert chk_body["qr_data_uri"].startswith("data:image/svg+xml")

    inv_id = chk_body["invoice"]["id"]
    utr_res = owner.post(
        f"/api/v1/clients/{cid}/invoices/{inv_id}/submit-utr",
        json={"utr": "434219876543"},
    )
    assert utr_res.status_code == 200
    assert utr_res.json()["upi_utr"] == "434219876543"

    sa = TestClient(app)
    assert (
        sa.post(
            "/api/v1/auth/login",
            json={"email": "sa@irecep.test", "password": "SuperPassword123!"},
        ).status_code
        == 200
    )
    paid = sa.post(f"/api/v1/admin/billing/mark-paid/{inv_id}")
    assert paid.status_code == 200
    assert paid.json()["status"] == "paid"
    assert paid.json()["cashfree_payment_id"] == "upi_utr:434219876543"

    after_confirm = owner.get(f"/api/v1/clients/{cid}/usage").json()
    assert after_confirm["subscription"]["plan_code"] == "enterprise"
    assert after_confirm["subscription"]["status"] == "active"

    gate_report = evaluate_release_gates(
        AppSettings(
            _env_file=None,
            app_env="production",
            auth_mode="enforced",
            auth_session_secret="super-strong-prod-secret-32chars!",
            merchant_upi_id="darion@okaxis",
            database_url="",
        )
    )
    assert gate_report["gates"]["C"]["checks"]["billing_payment_ready"] is True
    assert gate_report["gates"]["C"]["payment_modes"]["direct_upi_ready"] is True


def test_non_gst_supplier_issues_zero_gst_bill_of_supply(tmp_path: Path) -> None:
    shutil.copytree("configs/clients", tmp_path / "clients")
    get_auth_storage.cache_clear()
    get_billing_storage.cache_clear()

    settings = AppSettings(
        _env_file=None,
        app_env="test",
        auth_mode="enforced",
        client_configs_dir=tmp_path / "clients",
        merchant_upi_id="pavandarivemula111-3@okicici",
        merchant_upi_name="Darion Technologies",
        supplier_legal_name="Darion Technologies",
        supplier_gstin="",
        database_url="",
    )
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    owner = TestClient(app)
    signup = owner.post(
        "/api/v1/auth/signup",
        json={
            "full_name": "Nagarjuna Infra",
            "email": "ops@nagarjunainfra.in",
            "phone": "+919848033445",
            "password": "NagarjunaPass#2026",
            "agency_name": "Nagarjuna Infra",
            "vertical": "real_estate",
            "city": "Hyderabad",
        },
    )
    assert signup.status_code == 201
    cid = signup.json()["client_id"]
    assert (
        owner.post(
            "/api/v1/auth/mobile/verify-otp",
            json={"otp": signup.json()["dev_otp_preview"]},
        ).status_code
        == 200
    )

    chk = owner.post(
        f"/api/v1/clients/{cid}/billing/checkout",
        json={"plan_code": "pilot", "billing_cycle": "monthly"},
    )
    assert chk.status_code == 200
    inv = chk.json()["invoice"]
    assert inv["subtotal_inr"] == 999.0
    assert inv["gst_inr"] == 0.0
    assert inv["total_inr"] == 999.0
    assert "am=999.00" in chk.json()["upi_uri"]

    receipt = owner.get(f"/api/v1/invoices/{inv['id']}/receipt")
    assert receipt.status_code == 200
    assert "<h1>Bill of supply</h1>" in receipt.text
    assert "Darion Technologies" in receipt.text
    assert "Pending Registration" not in receipt.text
    assert "Amount due" in receipt.text
    assert "Open UPI app" in receipt.text
    signed_out = TestClient(app)
    assert signed_out.get(f"/api/v1/invoices/{inv['id']}/receipt?format=pdf").status_code == 401


def test_cashfree_whitelisted_bridge_urls_and_return_redirect(tmp_path: Path, monkeypatch) -> None:
    shutil.copytree("configs/clients", tmp_path / "clients")
    get_auth_storage.cache_clear()
    get_billing_storage.cache_clear()

    default_settings = AppSettings(
        _env_file=None,
        public_base_url="https://ireceptionist.darion.in/",
        cashfree_app_id="cf_app",
        cashfree_secret_key="cf_secret",
        cashfree_env="production",
        database_url="",
    )
    assert (
        build_cashfree_return_url(default_settings, "client_a")
        == "https://ireceptionist.darion.in/client/client_a?cf_order_id={order_id}"
    )
    assert (
        build_cashfree_checkout_redirect_url(
            default_settings,
            payment_session_id="session_123",
            cashfree_env="production",
            client_id="client_a",
        )
        is None
    )

    bridge_settings = AppSettings(
        _env_file=None,
        app_env="test",
        auth_mode="enforced",
        client_configs_dir=tmp_path / "clients",
        public_base_url="https://ireceptionist.darion.in",
        cashfree_app_id="cf_app_prod",
        cashfree_secret_key="cfsk_prod_secret",
        cashfree_env="production",
        cashfree_checkout_url="https://tech.darion.in/pay.html",
        cashfree_return_url="https://tech.darion.in/pay-return.html",
        database_url="",
    )
    assert (
        build_cashfree_return_url(bridge_settings, "client_a")
        == "https://tech.darion.in/pay-return.html?client_id=client_a&cf_order_id={order_id}"
    )
    redirect_url = build_cashfree_checkout_redirect_url(
        bridge_settings,
        payment_session_id="session_prod_abc",
        cashfree_env="production",
        client_id="client_a",
    )
    assert redirect_url == (
        "https://tech.darion.in/pay.html?session_id=session_prod_abc&mode=production&client_id=client_a"
    )

    captured_payload: dict[str, object] = {}

    class _FakeResp:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, object]:
            return {
                "order_id": "cf_bridge_001",
                "cf_order_id": "11223344",
                "payment_session_id": "session_bridge_001",
                "order_status": "ACTIVE",
            }

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args) -> None:
            return None

        async def post(self, url, headers=None, json=None):
            captured_payload["url"] = url
            captured_payload["json"] = json
            return _FakeResp()

    monkeypatch.setattr("ireceptionist.integrations.cashfree_client.httpx.AsyncClient", _FakeAsyncClient)

    order_res = asyncio.run(
        create_cashfree_order(
            client_id="client_a",
            plan_code="starter",
            billing_cycle="monthly",
            amount_inr=4999.0,
            customer_email="billing@clienta.in",
            customer_phone="+919848011223",
            customer_name="Client A",
            invoice_id="inv_1",
            settings=bridge_settings,
        )
    )
    assert order_res["payment_session_id"] == "session_bridge_001"
    sent_json = captured_payload["json"]
    assert isinstance(sent_json, dict)
    assert sent_json["order_meta"]["return_url"] == (
        "https://tech.darion.in/pay-return.html?client_id=client_a&cf_order_id={order_id}"
    )
    assert sent_json["order_meta"]["notify_url"] == (
        "https://ireceptionist.darion.in/api/v1/billing/webhooks/cashfree"
    )

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: bridge_settings
    client = TestClient(app)

    # Return bridge route validates IDs and strictly redirects to PUBLIC_BASE_URL
    good_ret = client.get(
        "/billing/cashfree/return",
        params={"client_id": "client_a", "cf_order_id": "cf_bridge_001"},
        follow_redirects=False,
    )
    assert good_ret.status_code == 302
    assert (
        good_ret.headers["location"]
        == "https://ireceptionist.darion.in/client/client_a?cf_order_id=cf_bridge_001"
    )

    bad_ret = client.get(
        "/billing/cashfree/return",
        params={"client_id": "https://evil.example", "cf_order_id": "bad/order"},
        follow_redirects=False,
    )
    assert bad_ret.status_code == 302
    assert bad_ret.headers["location"] == "https://ireceptionist.darion.in/client"

    # Checkout API returns checkout_redirect_url when CASHFREE_CHECKOUT_URL is configured
    signup = client.post(
        "/api/v1/auth/signup",
        json={
            "full_name": "Bridge Realty",
            "email": "pay@bridgerealty.in",
            "phone": "+919848055667",
            "password": "BridgePassword#2026",
            "agency_name": "Bridge Realty",
            "vertical": "real_estate",
            "city": "Hyderabad",
        },
    )
    assert signup.status_code == 201
    cid = signup.json()["client_id"]
    assert (
        client.post(
            "/api/v1/auth/mobile/verify-otp",
            json={"otp": signup.json()["dev_otp_preview"]},
        ).status_code
        == 200
    )
    chk = client.post(
        f"/api/v1/clients/{cid}/billing/checkout",
        json={"plan_code": "starter", "billing_cycle": "monthly"},
    )
    assert chk.status_code == 200
    assert chk.json()["checkout_redirect_url"] == (
        f"https://tech.darion.in/pay.html?session_id=session_bridge_001&mode=production&client_id={cid}"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("timeout", [False, True])
async def test_notice_retries_only_confirmed_rejections(tmp_path, monkeypatch, timeout):
    from datetime import UTC, datetime
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from ireceptionist.api import billing_routes as routes
    from ireceptionist.integrations.messaging import DispatchResult

    billing = BillingStorage(sqlite_path=str(tmp_path / "alerts.db"))
    settings = AppSettings(_env_file=None, database_url="", app_env="test")
    cfg = SimpleNamespace(client_id="demo", agency=SimpleNamespace(name="Demo", failover_agent_phone="+910000000000"))
    monkeypatch.setattr(routes, "list_client_configs", lambda *a, **kw: [cfg])
    monkeypatch.setattr(routes, "load_client_config", lambda *a, **kw: cfg)
    monkeypatch.setattr(billing, "get_client_usage_summary", lambda cid: {
        "usage": {"minutes_pct": 80, "voice_minutes_used": 80},
        "subscription": {"current_period_start": "2026-01-01", "included_voice_minutes": 100},
    })
    invoice = SimpleNamespace(id="inv", status="issued", created_at=datetime.now(UTC), invoice_number="1", total_inr=10)
    monkeypatch.setattr(billing, "list_invoices", lambda **kw: [invoice])
    rejected = DispatchResult("sms", "demo", False, "fake")
    accepted = DispatchResult("sms", "demo", True, "fake")
    send = AsyncMock(side_effect=[TimeoutError() if timeout else rejected] * 2 + [accepted] * 2)
    monkeypatch.setattr(routes, "_dispatcher_for_billing", lambda _: SimpleNamespace(send_system_alert=send))
    for expected in [0, 0 if timeout else 1, 0]:
        sweep = await routes.execute_billing_sweep(settings, billing)
        assert sweep["quota_alerts_emitted"] == len(sweep["dunning_actions"]) == expected
    assert send.await_count == (2 if timeout else 4)


def test_unknown_notice_requires_reconciliation_across_restarts(tmp_path):
    db = str(tmp_path / "alerts.db")
    billing = BillingStorage(sqlite_path=db)
    args = {"client_id": "demo", "idempotency_key": "key", "alert_type": "quota_100", "detail": "test"}
    token = billing.reserve_billing_alert(**args)
    assert token and billing.reconcile_billing_alert("demo", "key", token, "unknown")
    restarted = BillingStorage(sqlite_path=db)
    assert not restarted.reserve_billing_alert(**args)
    assert restarted.reconcile_billing_alert("demo", "key", token, "rejected")
    retry = restarted.reserve_billing_alert(**args)
    assert retry and retry != token
    assert not billing.reconcile_billing_alert("demo", "key", token, "rejected")
    assert restarted.reconcile_billing_alert("demo", "key", retry, "sent")
    assert not billing.reserve_billing_alert(**args)
