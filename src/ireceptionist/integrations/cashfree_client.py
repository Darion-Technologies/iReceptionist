"""Cashfree Payment Gateway client, webhook verification, Direct UPI QR, and GST Tax Invoice renderer."""

from __future__ import annotations

import base64
import hashlib
import hmac
from typing import Any
from urllib.parse import quote, urlencode
from uuid import uuid4

import httpx
import segno

from ireceptionist.integrations.billing_storage import PLAN_CATALOG
from ireceptionist.settings import AppSettings

CASHFREE_SANDBOX_BASE_URL = "https://sandbox.cashfree.com/pg"
CASHFREE_PRODUCTION_BASE_URL = "https://api.cashfree.com/pg"


def resolve_cashfree_env(settings: AppSettings) -> str:
    """Return normalized Cashfree environment ('sandbox' or 'production')."""
    env = settings.cashfree_env.strip().lower()
    return "production" if env == "production" else "sandbox"


def resolve_cashfree_base_url(settings: AppSettings) -> str:
    """Return Cashfree PG API base URL matching `CASHFREE_ENV`."""
    if resolve_cashfree_env(settings) == "production":
        return CASHFREE_PRODUCTION_BASE_URL
    return CASHFREE_SANDBOX_BASE_URL


def is_cashfree_configured(settings: AppSettings) -> bool:
    """Return True when both Cashfree App ID and Secret Key are configured."""
    return bool(settings.cashfree_app_id.strip() and settings.cashfree_secret_key.strip())


def build_cashfree_return_url(settings: AppSettings, client_id: str) -> str:
    """Build Cashfree `return_url`, preferring `CASHFREE_RETURN_URL` bridge when configured."""
    override = settings.cashfree_return_url.strip()
    if override:
        sep = "&" if "?" in override else "?"
        return f"{override}{sep}client_id={quote(client_id, safe='')}&cf_order_id={{order_id}}"
    public_base = settings.public_base_url.strip().rstrip("/")
    if public_base:
        return f"{public_base}/client/{quote(client_id, safe='')}?cf_order_id={{order_id}}"
    return ""


def build_cashfree_checkout_redirect_url(
    settings: AppSettings,
    *,
    payment_session_id: str | None,
    cashfree_env: str,
    client_id: str,
) -> str | None:
    """Build external whitelisted checkout launcher URL when `CASHFREE_CHECKOUT_URL` is set."""
    checkout_url = settings.cashfree_checkout_url.strip()
    session = (payment_session_id or "").strip()
    if not checkout_url or not session:
        return None
    sep = "&" if "?" in checkout_url else "?"
    query = urlencode(
        {
            "session_id": session,
            "mode": "production" if cashfree_env == "production" else "sandbox",
            "client_id": client_id,
        }
    )
    return f"{checkout_url}{sep}{query}"


def is_direct_upi_configured(settings: AppSettings) -> bool:
    return bool(settings.merchant_upi_id.strip())


def build_upi_payment_uri(
    *,
    upi_id: str,
    payee_name: str,
    amount_inr: float,
    transaction_note: str,
    transaction_ref: str = "",
) -> str:
    """Build a standard NPCI `upi://pay` deep link for any Indian UPI app."""
    params: dict[str, str] = {
        "pa": upi_id.strip(),
        "pn": (payee_name or "iReceptionist").strip()[:60],
        "am": f"{max(1.0, float(amount_inr)):.2f}",
        "cu": "INR",
        "tn": transaction_note.strip()[:50],
    }
    if transaction_ref.strip():
        params["tr"] = transaction_ref.strip()[:35]
    return f"upi://pay?{urlencode(params)}"


def render_upi_qr_data_uri(upi_uri: str) -> str:
    """Render an inline SVG data URI QR code for a UPI deep link."""
    return segno.make(upi_uri, error="m").svg_data_uri(scale=5, border=2, dark="#131313")


def verify_cashfree_signature(
    *,
    raw_body: bytes,
    timestamp: str,
    signature: str,
    secret_key: str,
) -> bool:
    """Verify Cashfree `x-webhook-signature` (Base64 HMAC-SHA256 of timestamp + raw_body)."""
    clean_secret = secret_key.strip()
    clean_ts = timestamp.strip()
    clean_sig = signature.strip()
    if not clean_secret or not clean_ts or not clean_sig:
        return False
    signed_payload = clean_ts.encode("utf-8") + raw_body
    digest = hmac.new(clean_secret.encode("utf-8"), signed_payload, hashlib.sha256).digest()
    expected = base64.b64encode(digest).decode("utf-8")
    return hmac.compare_digest(expected, clean_sig)


def _cashfree_headers(settings: AppSettings) -> dict[str, str]:
    return {
        "x-client-id": settings.cashfree_app_id.strip(),
        "x-client-secret": settings.cashfree_secret_key.strip(),
        "x-api-version": settings.cashfree_api_version.strip() or "2026-01-01",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def _sanitize_cashfree_id(value: str, fallback: str) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in value.strip())
    return (cleaned or fallback)[:48]


def _normalize_indian_phone(phone: str) -> str:
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    if len(digits) >= 10:
        return digits[-10:]
    return "9999999999"


async def create_cashfree_order(
    *,
    client_id: str,
    plan_code: str,
    billing_cycle: str,
    amount_inr: float,
    customer_email: str,
    customer_phone: str,
    customer_name: str,
    invoice_id: str,
    settings: AppSettings,
) -> dict[str, Any]:
    """Create a Cashfree PG order in INR rupees (or sandbox preview when keys are unset)."""
    order_id = _sanitize_cashfree_id(
        f"cf_{client_id[:14]}_{uuid4().hex[:10]}",
        f"cf_{uuid4().hex[:16]}",
    )
    customer_id = _sanitize_cashfree_id(f"cust_{client_id}", "cust_irecep")

    if not is_cashfree_configured(settings):
        if settings.app_env.lower() == "production":
            raise RuntimeError(
                "Cashfree billing is not configured in production (CASHFREE_APP_ID and CASHFREE_SECRET_KEY required)."
            )
        return {
            "mode": "sandbox",
            "order_id": order_id,
            "cf_order_id": f"cf_sandbox_{uuid4().hex[:8]}",
            "payment_session_id": None,
            "customer_id": customer_id,
            "cashfree_env": "sandbox",
            "status": "active",
            "detail": (
                f"Activated in local sandbox mode ({PLAN_CATALOG[plan_code]['name']}). "
                "Add CASHFREE_APP_ID and CASHFREE_SECRET_KEY to enable live Cashfree checkout."
            ),
        }

    base_url = resolve_cashfree_base_url(settings)
    public_base = settings.public_base_url.strip().rstrip("/")
    return_url = build_cashfree_return_url(settings, client_id)
    order_meta: dict[str, str] = {}
    if return_url:
        order_meta["return_url"] = return_url
    if public_base:
        order_meta["notify_url"] = f"{public_base}/api/v1/billing/webhooks/cashfree"

    payload: dict[str, Any] = {
        "order_id": order_id,
        "order_amount": round(float(amount_inr), 2),
        "order_currency": "INR",
        "customer_details": {
            "customer_id": customer_id,
            "customer_phone": _normalize_indian_phone(customer_phone),
            **({"customer_email": customer_email.strip()} if customer_email.strip() else {}),
            **({"customer_name": customer_name.strip()[:100]} if customer_name.strip() else {}),
        },
        "order_note": f"iReceptionist {PLAN_CATALOG[plan_code]['name']} ({billing_cycle})",
        "order_tags": {
            "client_id": client_id[:50],
            "plan_code": plan_code,
            "billing_cycle": billing_cycle,
            "invoice_id": invoice_id[:50],
        },
    }
    if order_meta:
        payload["order_meta"] = order_meta

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            f"{base_url}/orders",
            headers=_cashfree_headers(settings),
            json=payload,
        )
        resp.raise_for_status()
        data = resp.json()

    return {
        "mode": "cashfree",
        "order_id": str(data.get("order_id") or order_id),
        "cf_order_id": str(data.get("cf_order_id") or ""),
        "payment_session_id": str(data.get("payment_session_id") or ""),
        "customer_id": customer_id,
        "cashfree_env": resolve_cashfree_env(settings),
        "status": str(data.get("order_status") or "ACTIVE"),
        "detail": "Opening Cashfree secure payment checkout.",
    }


async def fetch_cashfree_order(
    *,
    order_id: str,
    settings: AppSettings,
) -> dict[str, Any]:
    """Fetch authoritative Cashfree order status via `GET /pg/orders/{order_id}`."""
    if not is_cashfree_configured(settings):
        raise RuntimeError("Cashfree credentials are not configured.")
    base_url = resolve_cashfree_base_url(settings)
    headers = _cashfree_headers(settings)
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(f"{base_url}/orders/{order_id}", headers=headers)
        resp.raise_for_status()
        order_data = resp.json()
        cf_payment_id = ""
        if str(order_data.get("order_status", "")).upper() == "PAID":
            pay_resp = await client.get(f"{base_url}/orders/{order_id}/payments", headers=headers)
            if pay_resp.status_code == 200:
                payments = pay_resp.json()
                if isinstance(payments, list):
                    for p in payments:
                        if str(p.get("payment_status", "")).upper() == "SUCCESS":
                            cf_payment_id = str(p.get("cf_payment_id") or "")
                            break
    return {
        "order_id": str(order_data.get("order_id") or order_id),
        "cf_order_id": str(order_data.get("cf_order_id") or ""),
        "order_status": str(order_data.get("order_status") or ""),
        "order_amount": float(order_data.get("order_amount") or 0.0),
        "order_tags": order_data.get("order_tags") or {},
        "cf_payment_id": cf_payment_id,
    }
