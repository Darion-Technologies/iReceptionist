"""Tests for Step 6 Razorpay Subscriptions, HMAC webhooks, and 18% GST invoicing."""

from __future__ import annotations

import hashlib
import hmac
import json
import shutil
from datetime import datetime
from decimal import Decimal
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
            "created_at": 1770000000,
            "payload": {
                "subscription": {"entity": {
                    "id": sub_id,
                    "current_start": int(datetime.fromisoformat(inv["period_start"] + "T00:00:00+00:00").timestamp()),
                    "current_end": int(datetime.fromisoformat(inv["period_end"] + "T00:00:00+00:00").timestamp()),
                }},
                "payment": {"entity": {
                    "id": "pay_RzpTest12345",
                    "amount": int(Decimal(str(inv["total_inr"])) * 100),
                    "status": "captured",
                    "currency": "INR",
                }},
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
            "created_at": 1770000001,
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
