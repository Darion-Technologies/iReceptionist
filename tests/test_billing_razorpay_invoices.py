"""Tests for Step 6 Razorpay Subscriptions, HMAC webhooks, and 18% GST invoicing."""

from __future__ import annotations

import hashlib
import hmac
import json
import shutil
from pathlib import Path

from fastapi.testclient import TestClient

from ireceptionist.api.app import create_app
from ireceptionist.api.auth_routes import get_auth_storage
from ireceptionist.api.billing_routes import get_billing_storage
from ireceptionist.settings import AppSettings, get_settings


def test_razorpay_checkout_webhook_and_gst_invoice(tmp_path: Path) -> None:
    shutil.copytree("configs/clients", tmp_path / "clients")
    get_auth_storage.cache_clear()
    get_billing_storage.cache_clear()

    webhook_secret = "rzp_test_webhook_secret_99"
    settings = AppSettings(
        app_env="test",
        auth_mode="enforced",
        client_configs_dir=tmp_path / "clients",
        razorpay_webhook_secret=webhook_secret,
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
    assert owner.post("/api/v1/auth/mobile/verify-otp", json={"otp": signup.json()["dev_otp_preview"]}).status_code == 200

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

    # Start sandbox Razorpay Subscription checkout -> activates & creates GST invoice
    chk = owner.post(
        f"/api/v1/clients/{cid}/billing/checkout",
        json={"plan_code": "growth", "billing_cycle": "monthly"},
    )
    assert chk.status_code == 200
    chk_body = chk.json()
    assert chk_body["mode"] == "sandbox"
    sub_id = chk_body["subscription_id"]
    inv = chk_body["invoice"]
    assert inv["subtotal_inr"] == 12999.0
    assert inv["gst_inr"] == round(12999.0 * 0.18, 2)
    assert inv["total_inr"] == round(12999.0 * 1.18, 2)
    assert inv["status"] == "issued"

    # Printable GST tax invoice HTML shows CGST + SGST (same state 36)
    receipt = owner.get(f"/api/v1/invoices/{inv['id']}/receipt")
    assert receipt.status_code == 200
    assert "CGST @ 9%" in receipt.text
    assert "SGST @ 9%" in receipt.text
    assert inv["invoice_number"] in receipt.text

    # Unauthenticated user cannot view tenant's invoice receipt
    anon = TestClient(app)
    assert anon.get(f"/api/v1/invoices/{inv['id']}/receipt").status_code == 401

    # Webhook rejects invalid signature with 401
    charged_payload = json.dumps(
        {
            "event": "subscription.charged",
            "payload": {
                "subscription": {"entity": {"id": sub_id, "notes": {"client_id": cid}}},
                "payment": {"entity": {"id": "pay_RzpTest12345"}},
            },
        }
    ).encode("utf-8")
    bad_wh = anon.post(
        "/api/v1/billing/webhooks/razorpay",
        content=charged_payload,
        headers={"X-Razorpay-Signature": "invalid"},
    )
    assert bad_wh.status_code == 401

    # Valid Razorpay webhook marks invoice PAID and keeps subscription ACTIVE
    good_sig = hmac.new(
        webhook_secret.encode("utf-8"), charged_payload, hashlib.sha256
    ).hexdigest()
    good_wh = anon.post(
        "/api/v1/billing/webhooks/razorpay",
        content=charged_payload,
        headers={"X-Razorpay-Signature": good_sig},
    )
    assert good_wh.status_code == 200

    inv_list = owner.get(f"/api/v1/clients/{cid}/invoices").json()["invoices"]
    assert inv_list[0]["status"] == "paid"
    assert inv_list[0]["razorpay_payment_id"] == "pay_RzpTest12345"

    # subscription.halted webhook triggers graceful inbound failover
    halted_payload = json.dumps(
        {
            "event": "subscription.halted",
            "payload": {"subscription": {"entity": {"id": sub_id}}},
        }
    ).encode("utf-8")
    halted_sig = hmac.new(
        webhook_secret.encode("utf-8"), halted_payload, hashlib.sha256
    ).hexdigest()
    assert (
        anon.post(
            "/api/v1/billing/webhooks/razorpay",
            content=halted_payload,
            headers={"X-Razorpay-Signature": halted_sig},
        ).status_code
        == 200
    )
    usage_after_halt = owner.get(f"/api/v1/clients/{cid}/usage").json()
    assert usage_after_halt["subscription"]["status"] == "paused"
    assert usage_after_halt["usage"]["should_failover"] is True


def test_annual_billing_cycle_and_production_sandbox_block(tmp_path: Path) -> None:
    import asyncio

    import pytest

    from ireceptionist.api.billing_routes import meter_booking_notifications
    from ireceptionist.integrations.billing_storage import BillingStorage
    from ireceptionist.integrations.razorpay_client import create_razorpay_subscription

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

    # Production blocks Razorpay sandbox auto-activation
    prod_settings = AppSettings(
        _env_file=None,
        app_env="production",
        auth_mode="enforced",
        auth_session_secret="prod-secret",
        database_url="postgresql://localhost/test",
    )
    with pytest.raises(RuntimeError, match="not configured in production"):
        asyncio.run(
            create_razorpay_subscription(
                client_id="t1",
                plan_code="starter",
                billing_cycle="monthly",
                customer_email="a@b.in",
                settings=prod_settings,
            )
        )


def test_live_razorpay_blocks_unpaid_plan_upgrade_until_webhook(tmp_path: Path, monkeypatch) -> None:
    shutil.copytree("configs/clients", tmp_path / "clients")
    get_auth_storage.cache_clear()
    get_billing_storage.cache_clear()

    webhook_secret = "rzp_live_webhook_secret_123"
    settings = AppSettings(
        _env_file=None,
        app_env="test",
        auth_mode="enforced",
        client_configs_dir=tmp_path / "clients",
        razorpay_key_id="rzp_test_key_123",
        razorpay_key_secret="rzp_test_secret_123",
        razorpay_webhook_secret=webhook_secret,
        razorpay_plan_ids_json=json.dumps({"enterprise_monthly": "plan_ent_m"}),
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
    blocked_plan = owner.put(
        f"/api/v1/clients/{cid}/subscription",
        json={"plan_code": "enterprise"},
    )
    assert blocked_plan.status_code == 403

    blocked_cycle = owner.put(
        f"/api/v1/clients/{cid}/subscription",
        json={"billing_cycle": "annual"},
    )
    assert blocked_cycle.status_code == 403

    # Updating overage_policy / gstin / billing_email without changing plan/cycle succeeds
    allowed_meta = owner.put(
        f"/api/v1/clients/{cid}/subscription",
        json={"overage_policy": "failover_cap", "gstin": "36AABCA1234E1Z5"},
    )
    assert allowed_meta.status_code == 200
    assert allowed_meta.json()["subscription"]["plan_code"] == "growth"

    # Live checkout attaches Razorpay IDs but does NOT upgrade plan_code before payment
    async def _fake_live_checkout(**kwargs):
        return {
            "mode": "live",
            "subscription_id": "sub_live_ent_001",
            "customer_id": "cust_live_001",
            "short_url": "https://rzp.io/i/live-ent-001",
            "status": "created",
            "detail": "Redirecting to Razorpay UPI Autopay / Card mandate checkout.",
        }

    monkeypatch.setattr(
        "ireceptionist.api.billing_routes.create_razorpay_subscription",
        _fake_live_checkout,
    )
    chk = owner.post(
        f"/api/v1/clients/{cid}/billing/checkout",
        json={"plan_code": "enterprise", "billing_cycle": "monthly"},
    )
    assert chk.status_code == 200
    assert chk.json()["mode"] == "live"
    assert chk.json()["summary"]["subscription"]["plan_code"] == "growth"
    assert chk.json()["summary"]["subscription"]["status"] == "trialing"
    assert chk.json()["summary"]["subscription"]["included_voice_minutes"] == 1500

    # Signed Razorpay webhook activates Enterprise plan and creates a paid GST invoice
    wh_body = json.dumps(
        {
            "event": "subscription.charged",
            "payload": {
                "subscription": {
                    "entity": {
                        "id": "sub_live_ent_001",
                        "notes": {
                            "client_id": cid,
                            "plan_code": "enterprise",
                            "billing_cycle": "monthly",
                        },
                    }
                },
                "payment": {"entity": {"id": "pay_live_ent_999"}},
            },
        }
    ).encode("utf-8")
    wh_sig = hmac.new(webhook_secret.encode("utf-8"), wh_body, hashlib.sha256).hexdigest()
    anon = TestClient(app)
    wh_res = anon.post(
        "/api/v1/billing/webhooks/razorpay",
        content=wh_body,
        headers={"X-Razorpay-Signature": wh_sig},
    )
    assert wh_res.status_code == 200

    after = owner.get(f"/api/v1/clients/{cid}/usage").json()
    assert after["subscription"]["plan_code"] == "enterprise"
    assert after["subscription"]["status"] == "active"
    assert after["subscription"]["included_voice_minutes"] == 4500

    invs = owner.get(f"/api/v1/clients/{cid}/invoices").json()["invoices"]
    assert len(invs) == 1
    assert invs[0]["status"] == "paid"
    assert invs[0]["subtotal_inr"] == 29999.0
    assert invs[0]["razorpay_payment_id"] == "pay_live_ent_999"

    # Superadmin can still adjust plan_code directly when needed
    sa = TestClient(app)
    assert (
        sa.post(
            "/api/v1/auth/login",
            json={"email": "sa@irecep.test", "password": "SuperPassword123!"},
        ).status_code
        == 200
    )
    sa_put = sa.put(
        f"/api/v1/clients/{cid}/subscription",
        json={"plan_code": "starter"},
    )
    assert sa_put.status_code == 200
    assert sa_put.json()["subscription"]["plan_code"] == "starter"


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

    # Cannot bypass Direct UPI payment via PUT /subscription
    assert (
        owner.put(
            f"/api/v1/clients/{cid}/subscription",
            json={"plan_code": "enterprise"},
        ).status_code
        == 403
    )

    # Start Direct UPI checkout -> creates issued GST invoice + UPI QR without upgrading yet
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
    assert chk_body["summary"]["subscription"]["plan_code"] == "growth"
    assert chk_body["summary"]["subscription"]["status"] == "trialing"

    inv_id = chk_body["invoice"]["id"]
    assert chk_body["invoice"]["plan_code"] == "enterprise"
    assert chk_body["invoice"]["total_inr"] == round(29999.0 * 1.18, 2)

    # Printable receipt displays Direct UPI QR
    receipt = owner.get(f"/api/v1/invoices/{inv_id}/receipt")
    assert receipt.status_code == 200
    assert "DIRECT UPI PAYMENT" in receipt.text
    assert "darion@okaxis" in receipt.text

    # Client submits 12-digit UTR
    utr_res = owner.post(
        f"/api/v1/clients/{cid}/invoices/{inv_id}/submit-utr",
        json={"utr": "434219876543"},
    )
    assert utr_res.status_code == 200
    assert utr_res.json()["upi_utr"] == "434219876543"

    # Still trialing on growth until Superadmin confirms bank credit
    before_confirm = owner.get(f"/api/v1/clients/{cid}/usage").json()
    assert before_confirm["subscription"]["plan_code"] == "growth"
    assert before_confirm["subscription"]["status"] == "trialing"

    # Superadmin clicks Mark Paid -> activates Enterprise plan + records UTR payment ref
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
    assert paid.json()["razorpay_payment_id"] == "upi_utr:434219876543"

    after_confirm = owner.get(f"/api/v1/clients/{cid}/usage").json()
    assert after_confirm["subscription"]["plan_code"] == "enterprise"
    assert after_confirm["subscription"]["status"] == "active"
    assert after_confirm["subscription"]["included_voice_minutes"] == 4500

    # Release Gate C recognizes Direct UPI as billing_payment_ready
    from ireceptionist.release_gates import evaluate_release_gates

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
    assert "BILL OF SUPPLY" in receipt.text
    assert "Darion Technologies" in receipt.text
    assert "Pending Registration" not in receipt.text



