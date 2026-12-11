"""Usage metering, quota status, and plan subscription management routes."""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import asdict
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field

from ireceptionist.api.auth_routes import (
    SessionCtxDep,
    SettingsDep,
    _require_client_admin,
    require_client_access,
    require_superadmin,
)
from ireceptionist.api.deps import (
    BillingStorageDep as BillingStorageDep,  # noqa: PLC0414
)
from ireceptionist.api.deps import OperationsStorageDep, StorageDep
from ireceptionist.api.deps import (
    get_billing_storage as get_billing_storage,  # noqa: PLC0414
)
from ireceptionist.config import (
    ClientConfigNotFoundError,
    list_client_configs,
    load_client_config,
)
from ireceptionist.integrations.billing_storage import (
    PLAN_CATALOG,
    ApiBillingCycle,
    ApiSubscriptionStatus,
    BillingCycle,
    BillingStorage,
    CostCategory,
    CostSource,
    CurrencyCode,
    InvoiceRecord,
    OveragePolicy,
    PlanCode,
    SubscriptionStatus,
)
from ireceptionist.integrations.cashfree_client import (
    build_cashfree_checkout_redirect_url,
    build_upi_payment_uri,
    create_cashfree_order,
    fetch_cashfree_order,
    is_cashfree_configured,
    is_direct_upi_configured,
    render_gst_invoice_html,
    render_gst_invoice_pdf,
    render_upi_qr_data_uri,
    resolve_cashfree_env,
    verify_cashfree_signature,
)
from ireceptionist.integrations.messaging import MessagingDispatcher
from ireceptionist.settings import AppSettings, get_settings  # noqa: F401


class SubscriptionUpdateRequest(BaseModel):
    plan_code: PlanCode | None = None
    billing_cycle: BillingCycle | None = None
    overage_policy: OveragePolicy | None = None
    status: SubscriptionStatus | None = None
    gstin: str | None = Field(default=None, max_length=20)
    billing_email: str | None = Field(default=None, max_length=160)


class RecordCallUsageRequest(BaseModel):
    call_session_id: str = Field(min_length=1)
    duration_seconds: int = Field(ge=1)


router = APIRouter()


def meter_booking_notifications(
    billing: BillingStorage,
    *,
    client_id: str,
    booking_id: str,
    whatsapp_sent: bool = False,
    sms_sent: bool = False,
    whatsapp_count: int | None = None,
    sms_count: int | None = None,
    provider: str = "dry_run",
    app_env: str = "development",
) -> None:
    """Record idempotent recipient-level notification usage events for WhatsApp and SMS."""
    if provider == "dry_run" and app_env.lower() == "production":
        return
    wa_qty = whatsapp_count if whatsapp_count is not None else (1 if whatsapp_sent else 0)
    sms_qty = sms_count if sms_count is not None else (1 if sms_sent else 0)
    if wa_qty > 0:
        billing.record_usage_event(
            client_id=client_id,
            metric_type="whatsapp_msg",
            quantity=float(wa_qty),
            idempotency_key=f"notif:{booking_id}:whatsapp",
            metadata={"booking_id": booking_id, "provider": provider, "recipients": wa_qty},
        )
    if sms_qty > 0:
        billing.record_usage_event(
            client_id=client_id,
            metric_type="sms_msg",
            quantity=float(sms_qty),
            idempotency_key=f"notif:{booking_id}:sms",
            metadata={"booking_id": booking_id, "provider": provider, "recipients": sms_qty},
        )


@router.get("/api/v1/clients/{client_id}/usage")
def get_client_usage(
    client_id: str,
    settings: SettingsDep,
    billing: BillingStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    require_client_access(client_id, settings, ctx)
    try:
        cfg = load_client_config(client_id, settings.client_configs_dir, database_url=settings.database_url)
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return billing.get_client_usage_summary(client_id, billing_email=cfg.agency.agent_email)


@router.put("/api/v1/clients/{client_id}/subscription")
def update_client_subscription(
    client_id: str,
    payload: SubscriptionUpdateRequest,
    settings: SettingsDep,
    billing: BillingStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    try:
        load_client_config(client_id, settings.client_configs_dir, database_url=settings.database_url)
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    is_superadmin = ctx.user is not None and ctx.user.global_role == "superadmin"
    current_sub = billing.get_or_create_subscription(client_id)

    if (
        payload.status is not None
        and settings.auth_mode.lower() == "enforced"
        and not is_superadmin
    ):
        raise HTTPException(
            status_code=403,
            detail="Only Superadmins can alter subscription lifecycle status directly.",
        )

    if (
        (
            settings.app_env.lower() == "production"
            or is_cashfree_configured(settings)
            or is_direct_upi_configured(settings)
        )
        and not is_superadmin
    ):
        plan_changed = payload.plan_code is not None and payload.plan_code != current_sub.plan_code
        cycle_changed = (
            payload.billing_cycle is not None and payload.billing_cycle != current_sub.billing_cycle
        )
        if plan_changed or cycle_changed:
            raise HTTPException(
                status_code=403,
                detail="Plan tier and billing cycle changes require completing UPI or Cashfree checkout.",
            )

    billing.update_subscription(
        client_id,
        plan_code=payload.plan_code,
        billing_cycle=payload.billing_cycle,
        overage_policy=payload.overage_policy,
        status=payload.status,
        gstin=payload.gstin,
        billing_email=payload.billing_email,
    )
    return billing.get_client_usage_summary(client_id)


@router.post("/api/v1/clients/{client_id}/usage/record-call", status_code=201)
async def record_call_usage_endpoint(
    client_id: str,
    payload: RecordCallUsageRequest,
    settings: SettingsDep,
    billing: BillingStorageDep,
    storage: StorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    try:
        load_client_config(client_id, settings.client_configs_dir, database_url=settings.database_url)
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    session = storage.get_call_session(payload.call_session_id)
    if session is not None:
        if session.client_id != client_id:
            raise HTTPException(
                status_code=403,
                detail="Call session belongs to a different tenant.",
            )
        end_ref = session.ended_at or datetime.now(UTC)
        authoritative_seconds = max(1, int((end_ref - session.started_at).total_seconds()))
    else:
        is_superadmin = ctx.user is not None and ctx.user.global_role == "superadmin"
        if settings.app_env.lower() == "production" and not is_superadmin:
            raise HTTPException(
                status_code=404,
                detail="Authoritative server call session not found; client-supplied call durations are rejected in production.",
            )
        authoritative_seconds = payload.duration_seconds

    event = billing.record_call_duration(
        client_id=client_id,
        call_session_id=payload.call_session_id,
        duration_seconds=authoritative_seconds,
    )
    alerts_emitted = await maybe_dispatch_quota_alert(client_id, settings, billing)
    return {
        "recorded": event is not None,
        "authoritative_seconds": authoritative_seconds,
        "idempotency_key": f"voice:{payload.call_session_id}",
        "alerts_emitted": alerts_emitted,
        "summary": billing.get_client_usage_summary(client_id),
    }


def _dispatcher_for_billing(settings: AppSettings) -> MessagingDispatcher:
    return MessagingDispatcher.from_settings(settings)


async def maybe_dispatch_quota_alert(
    client_id: str,
    settings: AppSettings,
    billing: BillingStorage,
) -> list[str]:
    """Emit idempotent 80% / 100% quota warning alerts via MessagingDispatcher."""
    try:
        cfg = load_client_config(client_id, settings.client_configs_dir, database_url=settings.database_url)
    except ClientConfigNotFoundError:
        return []
    summary = billing.get_client_usage_summary(client_id)
    usage = summary["usage"]
    sub = summary["subscription"]
    pct = float(usage["minutes_pct"])
    period_tag = sub["current_period_start"][:10]
    phone = cfg.agency.failover_agent_phone
    dispatcher = _dispatcher_for_billing(settings)
    emitted: list[str] = []

    if pct >= 100:
        key = f"quota_100:{client_id}:{period_tag}"
        if billing.record_billing_alert_once(
            idempotency_key=key,
            client_id=client_id,
            alert_type="quota_100",
            detail=f"{usage['voice_minutes_used']} / {sub['included_voice_minutes']} mins",
        ):
            msg = (
                f"[{cfg.agency.name}] You have reached 100% of your included monthly voice minutes "
                f"({usage['voice_minutes_used']}/{sub['included_voice_minutes']} mins)."
            )
            await dispatcher.send_system_alert(recipient_phone=phone, message=msg)
            emitted.append("quota_100")
    elif pct >= 80:
        key = f"quota_80:{client_id}:{period_tag}"
        if billing.record_billing_alert_once(
            idempotency_key=key,
            client_id=client_id,
            alert_type="quota_80",
            detail=f"{usage['voice_minutes_used']} / {sub['included_voice_minutes']} mins",
        ):
            msg = (
                f"[{cfg.agency.name}] Alert: {usage['minutes_pct']}% of monthly voice minutes used "
                f"({usage['voice_minutes_used']}/{sub['included_voice_minutes']} mins)."
            )
            await dispatcher.send_system_alert(recipient_phone=phone, message=msg)
            emitted.append("quota_80")
    return emitted


async def execute_billing_sweep(
    settings: AppSettings,
    billing: BillingStorage,
    *,
    reference_now: datetime | None = None,
) -> dict[str, Any]:
    """Run tenant quota checks and Day 0/3/7/14 unpaid invoice dunning automation."""
    now = reference_now or datetime.now(UTC)
    clients = list_client_configs(settings.client_configs_dir, database_url=settings.database_url)
    dispatcher = _dispatcher_for_billing(settings)
    quota_alerts = 0
    dunning_actions: list[dict[str, str]] = []

    for cfg in clients:
        emitted = await maybe_dispatch_quota_alert(cfg.client_id, settings, billing)
        quota_alerts += len(emitted)
        for inv in billing.list_invoices(client_id=cfg.client_id, limit=20):
            if inv.status != "issued":
                continue
            age_days = max(0, (now - inv.created_at).days)
            phone = cfg.agency.failover_agent_phone
            stages: list[tuple[int, str, str | None, str]] = [
                (14, "dunning_d14", "paused", f"Day 14 overdue: paused inbound voice for {inv.invoice_number} (INR {inv.total_inr:,.2f})."),
                (7, "dunning_d7", None, f"Day 7 notice: service pauses in 7 days unless {inv.invoice_number} is paid."),
                (3, "dunning_d3", "past_due", f"Day 3 urgent notice: payment overdue for {inv.invoice_number} (INR {inv.total_inr:,.2f})."),
                (0, "dunning_d0", None, f"Invoice {inv.invoice_number} (INR {inv.total_inr:,.2f}) issued and awaiting payment."),
            ]
            for min_days, alert_type, next_status, notice in stages:
                if age_days < min_days:
                    continue
                if next_status:
                    billing.update_subscription(cfg.client_id, status=next_status)  # type: ignore[arg-type]
                if billing.record_billing_alert_once(
                    idempotency_key=f"{alert_type}:{inv.id}",
                    client_id=cfg.client_id,
                    alert_type=alert_type,
                    detail=notice,
                ):
                    await dispatcher.send_system_alert(recipient_phone=phone, message=notice)
                    dunning_actions.append(
                        {"client_id": cfg.client_id, "invoice": inv.invoice_number, "stage": alert_type}
                    )
                break

    return {
        "checked_tenants": len(clients),
        "quota_alerts_emitted": quota_alerts,
        "dunning_actions": dunning_actions,
    }


def _serialize_invoice(inv: InvoiceRecord) -> dict[str, Any]:
    d = asdict(inv)
    d["created_at"] = inv.created_at.isoformat()
    return d


def _gst_rate_for_settings(settings: AppSettings) -> float:
    return 0.18 if settings.supplier_gstin.strip() else 0.0


def _upi_payload_for_invoice(inv: InvoiceRecord, settings: AppSettings) -> dict[str, str]:
    if not is_direct_upi_configured(settings) or inv.status == "paid" or inv.total_inr <= 0:
        return {}
    upi_uri = build_upi_payment_uri(
        upi_id=settings.merchant_upi_id.strip(),
        payee_name=settings.merchant_upi_name.strip() or settings.supplier_legal_name,
        amount_inr=inv.total_inr,
        transaction_note=f"iReceptionist {inv.invoice_number}",
        transaction_ref=inv.invoice_number.replace("/", "-"),
    )
    return {
        "upi_uri": upi_uri,
        "qr_data_uri": render_upi_qr_data_uri(upi_uri),
    }


@router.get("/api/v1/admin/usage", dependencies=[Depends(require_superadmin)])
def admin_usage_overview(
    settings: SettingsDep,
    billing: BillingStorageDep,
) -> dict[str, Any]:
    clients = list_client_configs(settings.client_configs_dir, database_url=settings.database_url)
    summaries, invoices = billing.get_admin_usage_summaries(
        [(cfg.client_id, cfg.agency.agent_email) for cfg in clients]
    )
    rows: list[dict[str, Any]] = []
    total_mrr = 0.0
    total_overage = 0.0
    total_minutes = 0
    for cfg in clients:
        s = summaries[cfg.client_id]
        sub = s["subscription"]
        usage = s["usage"]
        total_mrr += float(sub["monthly_price_inr"])
        total_overage += float(usage["overage_inr"])
        total_minutes += int(usage["voice_minutes_used"])
        rows.append(
            {
                "client_id": cfg.client_id,
                "agency_name": cfg.agency.name,
                "city": cfg.agency.city,
                "plan_code": sub["plan_code"],
                "plan_name": sub["plan_name"],
                "billing_cycle": sub["billing_cycle"],
                "overage_policy": sub["overage_policy"],
                "status": sub["status"],
                "monthly_price_inr": sub["monthly_price_inr"],
                "voice_minutes_used": usage["voice_minutes_used"],
                "included_voice_minutes": sub["included_voice_minutes"],
                "minutes_pct": usage["minutes_pct"],
                "notifications_used": usage["notifications_used"],
                "overage_inr": usage["overage_inr"],
                "estimated_cogs_inr": usage["estimated_cogs_inr"],
                "estimated_gross_margin_pct": usage["estimated_gross_margin_pct"],
                "quota_alert": usage["quota_alert"],
            }
        )
    return {
        "totals": {
            "clients": len(rows),
            "mrr_inr": round(total_mrr, 2),
            "overage_inr": round(total_overage, 2),
            "total_minutes": total_minutes,
        },
        "tenants": rows,
        "invoices": [_serialize_invoice(inv) for inv in invoices],
    }


@router.get("/api/v1/clients/{client_id}/invoices")
def list_client_invoices(
    client_id: str,
    settings: SettingsDep,
    billing: BillingStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    require_client_access(client_id, settings, ctx)
    try:
        load_client_config(client_id, settings.client_configs_dir, database_url=settings.database_url)
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {
        "cashfree_configured": is_cashfree_configured(settings),
        "cashfree_env": resolve_cashfree_env(settings),
        "direct_upi_configured": is_direct_upi_configured(settings),
        "merchant_upi_id": settings.merchant_upi_id.strip(),
        "invoices": [
            {**_serialize_invoice(inv), **_upi_payload_for_invoice(inv, settings)}
            for inv in billing.list_invoices(client_id=client_id)
        ],
    }


class CheckoutRequest(BaseModel):
    plan_code: PlanCode = "growth"
    billing_cycle: BillingCycle = "monthly"


class CashfreeVerifyRequest(BaseModel):
    order_id: str = Field(min_length=4, max_length=64)


class SubmitUtrRequest(BaseModel):
    utr: str = Field(min_length=6, max_length=32, pattern=r"^[A-Za-z0-9_-]{6,32}$")


def _activate_paid_cashfree_order(
    *,
    billing: BillingStorage,
    settings: AppSettings,
    client_id: str,
    order_id: str,
    payment_ref: str,
    fallback_plan_code: str = "",
    fallback_billing_cycle: str = "",
) -> InvoiceRecord:
    existing_inv = (
        billing.get_invoice_by_cashfree_order_id(order_id) if order_id else None
    )

    raw_plan = (existing_inv.plan_code if existing_inv else "") or fallback_plan_code
    raw_cycle = (existing_inv.billing_cycle if existing_inv else "") or fallback_billing_cycle
    paid_plan: PlanCode | None = raw_plan if raw_plan in PLAN_CATALOG else None  # type: ignore[assignment]
    paid_cycle: BillingCycle | None = (
        raw_cycle if raw_cycle in ("monthly", "annual") else None  # type: ignore[assignment]
    )

    billing.update_subscription(
        client_id,
        plan_code=paid_plan,
        billing_cycle=paid_cycle,
        status="active",
    )

    if existing_inv is not None:
        paid = billing.mark_invoice_paid(existing_inv.id, cashfree_payment_id=payment_ref)
        assert paid is not None
        return paid

    summary = billing.get_client_usage_summary(client_id)
    subtotal = float(summary["subscription"]["cycle_price_inr"]) + float(
        summary["usage"]["overage_inr"]
    )
    return billing.create_invoice(
        client_id=client_id,
        subtotal_inr=subtotal,
        status="paid",
        cashfree_order_id=order_id,
        cashfree_payment_id=payment_ref,
        plan_code=str(summary["subscription"]["plan_code"]),
        billing_cycle=str(summary["subscription"]["billing_cycle"]),
        gst_rate=_gst_rate_for_settings(settings),
    )


@router.post("/api/v1/clients/{client_id}/billing/checkout")
async def start_billing_checkout(
    client_id: str,
    payload: CheckoutRequest,
    settings: SettingsDep,
    billing: BillingStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    try:
        cfg = load_client_config(client_id, settings.client_configs_dir, database_url=settings.database_url)
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    sub = billing.get_or_create_subscription(client_id, billing_email=cfg.agency.agent_email)
    spec = PLAN_CATALOG[payload.plan_code]
    subtotal = (
        float(spec["annual_monthly_inr"]) * 12
        if payload.billing_cycle == "annual"
        else float(spec["monthly_price_inr"])
    )
    gst_rate = _gst_rate_for_settings(settings)

    if not is_cashfree_configured(settings) and is_direct_upi_configured(settings):
        inv = billing.create_invoice(
            client_id=client_id,
            subtotal_inr=subtotal,
            status="issued",
            plan_code=payload.plan_code,
            billing_cycle=payload.billing_cycle,
            gst_rate=gst_rate,
        )
        upi_extra = _upi_payload_for_invoice(inv, settings)
        inv_dict = {**_serialize_invoice(inv), **upi_extra}
        return {
            "mode": "direct_upi",
            "order_id": sub.cashfree_order_id,
            "customer_id": sub.cashfree_customer_id,
            "payment_session_id": None,
            "cashfree_env": resolve_cashfree_env(settings),
            "status": sub.status,
            "merchant_upi_id": settings.merchant_upi_id.strip(),
            "detail": (
                f"Scan the UPI QR or pay ₹{inv.total_inr:,.2f} to {settings.merchant_upi_id.strip()}, "
                "then submit your 12-digit UTR to activate."
            ),
            **upi_extra,
            "invoice": inv_dict,
            "summary": billing.get_client_usage_summary(client_id),
        }

    total_inr = float(
        (Decimal(str(subtotal)) * (Decimal(1) + Decimal(str(gst_rate)))).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
    )
    inv_preview_id = f"pending_{client_id[:16]}"
    try:
        checkout = await create_cashfree_order(
            client_id=client_id,
            plan_code=payload.plan_code,
            billing_cycle=payload.billing_cycle,
            amount_inr=total_inr,
            customer_email=sub.billing_email or cfg.agency.agent_email,
            customer_phone=cfg.agency.failover_agent_phone,
            customer_name=cfg.agency.name,
            invoice_id=inv_preview_id,
            settings=settings,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    is_sandbox = (
        checkout["mode"] == "sandbox"
        and settings.app_env.lower() in ("test", "development")
    )
    if is_sandbox:
        sub = billing.update_subscription(
            client_id,
            plan_code=payload.plan_code,
            billing_cycle=payload.billing_cycle,
        )
    billing.attach_cashfree_order(
        client_id=client_id,
        customer_id=checkout["customer_id"],
        order_id=checkout["order_id"],
        status="active" if is_sandbox else sub.status,
    )
    inv = billing.create_invoice(
        client_id=client_id,
        subtotal_inr=subtotal,
        status="issued",
        cashfree_order_id=checkout["order_id"],
        plan_code=payload.plan_code,
        billing_cycle=payload.billing_cycle,
        gst_rate=gst_rate,
    )
    checkout_redirect_url = (
        build_cashfree_checkout_redirect_url(
            settings,
            payment_session_id=checkout.get("payment_session_id"),
            cashfree_env=str(checkout.get("cashfree_env") or "sandbox"),
            client_id=client_id,
        )
        if checkout.get("mode") == "cashfree"
        else None
    )
    return {
        **checkout,
        "checkout_redirect_url": checkout_redirect_url,
        "invoice": _serialize_invoice(inv),
        "summary": billing.get_client_usage_summary(client_id),
    }


_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


@router.get("/billing/cashfree/return", include_in_schema=False)
def cashfree_return_bridge(
    settings: SettingsDep,
    client_id: str = Query(default="", max_length=80),
    cf_order_id: str = Query(default="", max_length=80),
) -> RedirectResponse:
    """Bounce Cashfree `return_url` safely back to the primary portal without open redirects."""
    public_base = settings.public_base_url.strip().rstrip("/")
    clean_client = client_id.strip() if _SAFE_ID_RE.match(client_id.strip()) else ""
    clean_order = cf_order_id.strip() if _SAFE_ID_RE.match(cf_order_id.strip()) else ""
    if clean_client:
        path = f"/client/{quote(clean_client, safe='')}"
        if clean_order:
            path = f"{path}?cf_order_id={quote(clean_order, safe='')}"
    else:
        path = "/client"
    target = f"{public_base}{path}" if public_base else path
    return RedirectResponse(url=target, status_code=302)


@router.post("/api/v1/clients/{client_id}/billing/cashfree/verify")
async def verify_cashfree_checkout_order(
    client_id: str,
    payload: CashfreeVerifyRequest,
    settings: SettingsDep,
    billing: BillingStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    """Verify a Cashfree order server-side via `GET /pg/orders/{order_id}` before fulfilling."""
    _require_client_admin(client_id, settings, ctx)
    order_id = payload.order_id.strip()
    inv = billing.get_invoice_by_cashfree_order_id(order_id)
    sub = billing.get_or_create_subscription(client_id)
    if inv is not None and inv.client_id != client_id:
        raise HTTPException(status_code=403, detail="Order belongs to a different tenant.")

    try:
        order_info = await fetch_cashfree_order(order_id=order_id, settings=settings)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    tags = order_info.get("order_tags") or {}
    tag_client = str(tags.get("client_id") or "").strip()
    if tag_client and tag_client != client_id:
        raise HTTPException(status_code=403, detail="Order belongs to a different tenant.")
    if inv is None and sub.cashfree_order_id != order_id and tag_client != client_id:
        raise HTTPException(status_code=404, detail="Cashfree order not found for this tenant.")

    order_status = str(order_info.get("order_status") or "").upper()
    if order_status != "PAID":
        return {
            "verified": False,
            "order_id": order_id,
            "order_status": order_status,
            "summary": billing.get_client_usage_summary(client_id),
        }

    order_amount = float(order_info.get("order_amount") or 0.0)
    if inv is not None and order_amount > 0 and abs(order_amount - inv.total_inr) > 1.0:
        raise HTTPException(
            status_code=409,
            detail="Verified order amount does not match invoice total.",
        )

    payment_ref = str(order_info.get("cf_payment_id") or "").strip() or f"cf_order:{order_id}"
    paid_inv = _activate_paid_cashfree_order(
        billing=billing,
        settings=settings,
        client_id=client_id,
        order_id=order_id,
        payment_ref=payment_ref,
        fallback_plan_code=str(tags.get("plan_code") or ""),
        fallback_billing_cycle=str(tags.get("billing_cycle") or ""),
    )
    return {
        "verified": True,
        "order_id": order_id,
        "order_status": "PAID",
        "invoice": _serialize_invoice(paid_inv),
        "summary": billing.get_client_usage_summary(client_id),
    }


@router.post("/api/v1/clients/{client_id}/invoices/{invoice_id}/submit-utr")
async def submit_invoice_upi_utr(
    client_id: str,
    invoice_id: str,
    payload: SubmitUtrRequest,
    settings: SettingsDep,
    billing: BillingStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    inv = billing.get_invoice(invoice_id)
    if inv is None or inv.client_id != client_id:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    if inv.status == "paid":
        raise HTTPException(status_code=400, detail="Invoice is already marked paid.")
    updated = billing.set_invoice_upi_utr(invoice_id, payload.utr)
    assert updated is not None
    alert_phone = settings.merchant_alert_phone.strip()
    if alert_phone:
        plan_note = f" ({updated.plan_code}/{updated.billing_cycle})" if updated.plan_code else ""
        msg = (
            f"[iReceptionist UPI] Tenant {client_id} submitted UTR {updated.upi_utr} "
            f"for {updated.invoice_number} (INR {updated.total_inr:,.2f}){plan_note}. "
            "Verify bank credit and tap Mark Paid in /admin."
        )
        await _dispatcher_for_billing(settings).send_system_alert(
            recipient_phone=alert_phone, message=msg
        )
    return {**_serialize_invoice(updated), **_upi_payload_for_invoice(updated, settings)}


@router.post("/api/v1/clients/{client_id}/billing/generate-invoice", status_code=201)
def generate_cycle_invoice(
    client_id: str,
    settings: SettingsDep,
    billing: BillingStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    try:
        load_client_config(client_id, settings.client_configs_dir, database_url=settings.database_url)
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    summary = billing.get_client_usage_summary(client_id)
    subtotal = float(summary["subscription"]["cycle_price_inr"]) + float(
        summary["usage"]["overage_inr"]
    )
    inv = billing.create_invoice(
        client_id=client_id,
        subtotal_inr=subtotal,
        status="issued",
        plan_code=str(summary["subscription"]["plan_code"]),
        billing_cycle=str(summary["subscription"]["billing_cycle"]),
        gst_rate=_gst_rate_for_settings(settings),
    )
    return {**_serialize_invoice(inv), **_upi_payload_for_invoice(inv, settings)}


@router.get("/api/v1/invoices/{invoice_id}/receipt", response_model=None)
def get_invoice_receipt(
    invoice_id: str,
    settings: SettingsDep,
    billing: BillingStorageDep,
    ctx: SessionCtxDep,
    format: Literal["html", "pdf"] = Query(default="html"),
) -> Response:
    inv = billing.get_invoice(invoice_id)
    if inv is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    require_client_access(inv.client_id, settings, ctx)
    sub = billing.get_or_create_subscription(inv.client_id)
    try:
        agency_name = load_client_config(
            inv.client_id, settings.client_configs_dir, database_url=settings.database_url
        ).agency.name
    except ClientConfigNotFoundError:
        agency_name = inv.client_id
    if format == "pdf":
        pdf_bytes = render_gst_invoice_pdf(
            invoice=inv,
            subscription=sub,
            agency_name=agency_name,
            supplier_name=settings.supplier_legal_name,
            supplier_gstin=settings.supplier_gstin,
            supplier_state_code=settings.supplier_state_code,
        )
        safe_filename = inv.invoice_number.replace("/", "-") + ".pdf"
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{safe_filename}"'},
        )
    html_body = render_gst_invoice_html(
        invoice=inv,
        subscription=sub,
        agency_name=agency_name,
        supplier_name=settings.supplier_legal_name,
        supplier_gstin=settings.supplier_gstin,
        supplier_state_code=settings.supplier_state_code,
        upi_id=settings.merchant_upi_id.strip(),
        upi_payee_name=settings.merchant_upi_name.strip() or settings.supplier_legal_name,
    )
    return HTMLResponse(content=html_body)


class BillingSweepRequest(BaseModel):
    reference_now_iso: str | None = None


@router.post("/api/v1/admin/billing/run-sweep", dependencies=[Depends(require_superadmin)])
async def admin_run_billing_sweep(
    settings: SettingsDep,
    billing: BillingStorageDep,
    payload: BillingSweepRequest | None = None,
) -> dict[str, Any]:
    ref_dt: datetime | None = None
    if payload and payload.reference_now_iso:
        try:
            ref_dt = datetime.fromisoformat(payload.reference_now_iso)
            if ref_dt.tzinfo is None:
                ref_dt = ref_dt.replace(tzinfo=UTC)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Invalid reference_now_iso.") from exc
    return await execute_billing_sweep(settings, billing, reference_now=ref_dt)


@router.post(
    "/api/v1/admin/billing/mark-paid/{invoice_id}",
    dependencies=[Depends(require_superadmin)],
)
def admin_mark_invoice_paid(
    invoice_id: str,
    billing: BillingStorageDep,
) -> dict[str, Any]:
    existing = billing.get_invoice(invoice_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    ref = "" if existing.upi_utr else f"manual_{invoice_id[:8]}"
    inv = billing.mark_invoice_paid(invoice_id, cashfree_payment_id=ref)
    assert inv is not None
    paid_plan: PlanCode | None = inv.plan_code if inv.plan_code in PLAN_CATALOG else None  # type: ignore[assignment]
    paid_cycle: BillingCycle | None = (
        inv.billing_cycle if inv.billing_cycle in ("monthly", "annual") else None  # type: ignore[assignment]
    )
    billing.update_subscription(
        inv.client_id,
        plan_code=paid_plan,
        billing_cycle=paid_cycle,
        status="active",
    )
    return _serialize_invoice(inv)


@router.post("/api/v1/billing/webhooks/cashfree")
async def cashfree_webhook(
    request: Request,
    settings: SettingsDep,
    billing: BillingStorageDep,
) -> dict[str, Any]:
    body_bytes = await request.body()
    secret = settings.cashfree_secret_key.strip()
    strict_mode = (
        settings.app_env.lower() == "production"
        or settings.auth_mode.lower() == "enforced"
    )
    if strict_mode and not secret:
        raise HTTPException(
            status_code=503,
            detail="CASHFREE_SECRET_KEY is not configured.",
        )
    if secret:
        sig = request.headers.get("x-webhook-signature", "")
        ts = request.headers.get("x-webhook-timestamp", "")
        if not verify_cashfree_signature(
            raw_body=body_bytes,
            timestamp=ts,
            signature=sig,
            secret_key=secret,
        ):
            raise HTTPException(status_code=401, detail="Invalid Cashfree webhook signature.")
        try:
            ts_num = float(ts.strip())
            ts_sec = ts_num / 1000.0 if ts_num > 1e12 else ts_num
        except ValueError as exc:
            raise HTTPException(status_code=401, detail="Invalid Cashfree webhook timestamp.") from exc
        if abs(time.time() - ts_sec) > 300:
            raise HTTPException(status_code=401, detail="Stale Cashfree webhook timestamp.")

    try:
        event_data = json.loads(body_bytes.decode("utf-8") or "{}")
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Invalid webhook JSON payload.") from exc

    event_type = str(event_data.get("type") or event_data.get("event") or "")
    data = event_data.get("data") or {}
    order_entity = data.get("order") or {}
    payment_entity = data.get("payment") or {}
    sub_entity = data.get("subscription_details") or {}

    order_id = str(order_entity.get("order_id") or "")
    sub_id = str(sub_entity.get("subscription_id") or "")
    tags = order_entity.get("order_tags") or {}

    inv = billing.get_invoice_by_cashfree_order_id(order_id) if order_id else None
    sub = billing.get_by_cashfree_order_id(order_id or sub_id) if (order_id or sub_id) else None
    target_client = (
        (inv.client_id if inv else "")
        or (sub.client_id if sub else "")
        or str(tags.get("client_id") or "")
    )
    if not target_client:
        return {"received": True, "ignored": True, "reason": "unknown_tenant"}

    payment_id = str(payment_entity.get("cf_payment_id") or payment_entity.get("payment_id") or "")
    body_digest = hashlib.sha256(body_bytes).hexdigest()[:24]
    wh_key = f"cf:{event_type}:{order_id or sub_id}:{payment_id or body_digest}"
    if not billing.record_webhook_event_once(
        provider="cashfree", idempotency_key=wh_key, event_name=event_type
    ):
        return {"received": True, "duplicate": True, "event": event_type, "client_id": target_client}

    if event_type in ("PAYMENT_SUCCESS_WEBHOOK", "SUBSCRIPTION_PAYMENT_SUCCESS"):
        pay_status = str(payment_entity.get("payment_status") or "SUCCESS").upper()
        if pay_status == "PENDING":
            return {
                "received": True,
                "event": event_type,
                "client_id": target_client,
                "pending": True,
            }
        if pay_status != "SUCCESS":
            return {
                "received": True,
                "event": event_type,
                "client_id": target_client,
                "ignored": True,
                "reason": f"payment_status_{pay_status}",
            }
        verified_payment_ref = payment_id or (f"cf_order:{order_id}" if order_id else "")
        if event_type == "PAYMENT_SUCCESS_WEBHOOK" and order_id and is_cashfree_configured(settings):
            try:
                order_info = await fetch_cashfree_order(order_id=order_id, settings=settings)
            except httpx.HTTPError as exc:
                raise HTTPException(
                    status_code=502,
                    detail="Failed to verify order status with Cashfree.",
                ) from exc
            if str(order_info.get("order_status") or "").upper() != "PAID":
                return {
                    "received": True,
                    "event": event_type,
                    "client_id": target_client,
                    "ignored": True,
                    "reason": "order_not_paid",
                }
            remote_tags = order_info.get("order_tags") or {}
            remote_client = str(remote_tags.get("client_id") or "")
            if remote_client and remote_client != target_client:
                return {
                    "received": True,
                    "event": event_type,
                    "client_id": target_client,
                    "ignored": True,
                    "reason": "tenant_mismatch",
                }
            if inv is not None and order_info.get("order_amount") is not None:
                try:
                    paid_amount = float(order_info["order_amount"])
                except (TypeError, ValueError):
                    paid_amount = -1.0
                if abs(paid_amount - float(inv.total_inr)) > 0.01:
                    return {
                        "received": True,
                        "event": event_type,
                        "client_id": target_client,
                        "ignored": True,
                        "reason": "amount_mismatch",
                    }
            verified_payment_ref = str(order_info.get("cf_payment_id") or verified_payment_ref)

        _activate_paid_cashfree_order(
            billing=billing,
            settings=settings,
            client_id=target_client,
            order_id=order_id,
            payment_ref=verified_payment_ref,
            fallback_plan_code=str(tags.get("plan_code") or ""),
            fallback_billing_cycle=str(tags.get("billing_cycle") or ""),
        )
    elif event_type == "SUBSCRIPTION_PAYMENT_FAILED":
        billing.update_subscription(target_client, status="past_due")
    elif event_type == "SUBSCRIPTION_STATUS_CHANGED":
        sub_status = str(sub_entity.get("subscription_status") or "").upper()
        if sub_status == "ACTIVE":
            billing.update_subscription(target_client, status="active")
        elif sub_status in ("ON_HOLD", "PAUSED", "CUSTOMER_PAUSED"):
            billing.update_subscription(target_client, status="paused")
        elif sub_status in ("CANCELLED", "CUSTOMER_CANCELLED", "EXPIRED", "COMPLETED"):
            billing.update_subscription(target_client, status="cancelled")

    return {"received": True, "event": event_type, "client_id": target_client}


class RecordCostRequest(BaseModel):
    client_id: str = Field(default="*", min_length=1, max_length=64)
    cost_category: CostCategory
    provider_name: str = Field(min_length=2, max_length=80)
    amount_inr: float = Field(ge=0.0)
    cost_source: CostSource = "invoice_reconciled"
    period_start: str = Field(min_length=8, max_length=32)
    period_end: str = Field(min_length=8, max_length=32)
    external_reference: str = Field(default="", max_length=120)
    idempotency_key: str = Field(default="", max_length=160)
    notes: str = Field(default="", max_length=400)


def _safe_div(num: float, den: float) -> float | None:
    return round(num / den, 2) if den > 0 else None


def _compute_tenant_unit_economics(
    *,
    client_id: str,
    billing: BillingStorage,
    storage: Any,
    ops: Any,
) -> dict[str, Any]:
    summary = billing.get_client_usage_summary(client_id)
    sub = summary["subscription"]
    usage = summary["usage"]
    costs = billing.list_provider_costs(client_id=client_id, limit=500)

    reconciled_total = sum(c.amount_inr for c in costs if c.cost_source == "invoice_reconciled")
    estimate_ledger_total = sum(c.amount_inr for c in costs if c.cost_source != "invoice_reconciled")
    cac_onboarding_total = sum(
        c.amount_inr for c in costs if c.cost_category in {"sales_cac", "onboarding"}
    )
    operating_reconciled = sum(
        c.amount_inr
        for c in costs
        if c.cost_source == "invoice_reconciled" and c.cost_category not in {"sales_cac", "onboarding"}
    )
    by_category: dict[str, float] = {}
    for c in costs:
        by_category[c.cost_category] = round(by_category.get(c.cost_category, 0.0) + c.amount_inr, 2)

    authoritative_cogs = (
        round(operating_reconciled, 2)
        if operating_reconciled > 0
        else float(usage["estimated_cogs_inr"])
    )
    cost_basis = "invoice_reconciled" if operating_reconciled > 0 else "rate_card_estimate"

    mrr_inr = float(sub["monthly_price_inr"])
    arr_inr = round(mrr_inr * 12, 2)
    total_revenue_inr = round(mrr_inr + float(usage["overage_inr"]), 2)
    gross_margin_inr = round(total_revenue_inr - authoritative_cogs, 2)
    gross_margin_pct = (
        round((gross_margin_inr / total_revenue_inr) * 100, 1)
        if total_revenue_inr > 0
        else None
    )
    contribution_margin_inr = round(total_revenue_inr - authoritative_cogs - cac_onboarding_total, 2)

    calls, leads, bookings = storage.list_dashboard_records(client_id=client_id)
    qualified_count = sum(1 for ld in leads if ld.qualification_status == "qualified")
    booked_count = sum(1 for b in bookings if b.confirmation_status != "cancelled")
    funnel = ops.compute_conversion_funnel(client_id)
    verified_outcomes = int(funnel["opportunities_recovered"])

    voice_mins = int(usage["voice_minutes_used"])
    payback_months = (
        round(cac_onboarding_total / gross_margin_inr, 1)
        if cac_onboarding_total > 0 and gross_margin_inr > 0
        else None
    )

    alert_reasons: list[str] = []
    if gross_margin_pct is not None and gross_margin_pct < 65.0:
        alert_reasons.append(f"Direct gross margin {gross_margin_pct}% is below 65% target.")
    if contribution_margin_inr < 0:
        alert_reasons.append(f"Negative contribution margin (₹{contribution_margin_inr:,.2f}).")
    if sub["plan_code"] != "enterprise" and sub["overage_policy"] == "auto_overage" and usage["overage_inr"] > mrr_inr:
        alert_reasons.append("High overage concentration exceeding base subscription MRR.")

    return {
        "client_id": client_id,
        "plan_code": sub["plan_code"],
        "status": sub["status"],
        "cost_basis": cost_basis,
        "mrr_inr": round(mrr_inr, 2),
        "arr_inr": arr_inr,
        "overage_inr": round(float(usage["overage_inr"]), 2),
        "total_revenue_inr": total_revenue_inr,
        "reconciled_cogs_inr": round(operating_reconciled, 2),
        "reconciled_total_with_cac_inr": round(reconciled_total, 2),
        "rate_card_estimate_cogs_inr": round(float(usage["estimated_cogs_inr"]) + estimate_ledger_total, 2),
        "authoritative_operating_cogs_inr": authoritative_cogs,
        "cac_and_onboarding_inr": round(cac_onboarding_total, 2),
        "gross_margin_inr": gross_margin_inr,
        "gross_margin_pct": gross_margin_pct,
        "target_gross_margin_pct": 65.0,
        "contribution_margin_inr": contribution_margin_inr,
        "payback_months": payback_months,
        "unit_costs": {
            "cost_per_minute_inr": _safe_div(authoritative_cogs, voice_mins),
            "cost_per_conversation_inr": _safe_div(authoritative_cogs, len(calls)),
            "cost_per_qualified_lead_inr": _safe_div(authoritative_cogs, qualified_count),
            "cost_per_appointment_inr": _safe_div(authoritative_cogs, booked_count),
            "cost_per_verified_outcome_inr": _safe_div(authoritative_cogs, verified_outcomes),
        },
        "costs_by_category_inr": by_category,
        "cost_alerts": alert_reasons,
    }


@router.get("/api/v1/clients/{client_id}/unit-economics")
def get_client_unit_economics(
    client_id: str,
    settings: SettingsDep,
    billing: BillingStorageDep,
    storage: StorageDep,
    ops: OperationsStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    require_client_access(client_id, settings, ctx)
    try:
        load_client_config(client_id, settings.client_configs_dir, database_url=settings.database_url)
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _compute_tenant_unit_economics(
        client_id=client_id, billing=billing, storage=storage, ops=ops
    )


@router.post("/api/v1/admin/costs", status_code=201, dependencies=[Depends(require_superadmin)])
def admin_record_provider_cost(
    payload: RecordCostRequest,
    billing: BillingStorageDep,
) -> dict[str, Any]:
    entry, created = billing.record_provider_cost(
        client_id=payload.client_id,
        cost_category=payload.cost_category,
        provider_name=payload.provider_name,
        amount_inr=payload.amount_inr,
        cost_source=payload.cost_source,
        period_start=payload.period_start,
        period_end=payload.period_end,
        external_reference=payload.external_reference,
        idempotency_key=payload.idempotency_key,
        notes=payload.notes,
    )
    d = asdict(entry)
    d["recorded_at"] = entry.recorded_at.isoformat()
    return {"created": created, "entry": d}


@router.get("/api/v1/admin/unit-economics", dependencies=[Depends(require_superadmin)])
def admin_unit_economics_overview(
    settings: SettingsDep,
    billing: BillingStorageDep,
    storage: StorageDep,
    ops: OperationsStorageDep,
) -> dict[str, Any]:
    clients = list_client_configs(settings.client_configs_dir, database_url=settings.database_url)
    tenants = [
        _compute_tenant_unit_economics(
            client_id=cfg.client_id, billing=billing, storage=storage, ops=ops
        )
        for cfg in clients
    ]
    platform_overhead_costs = billing.list_provider_costs(client_id="*", limit=500)
    platform_overhead_inr = round(
        sum(c.amount_inr for c in platform_overhead_costs if c.client_id == "*"), 2
    )
    total_mrr = round(sum(t["mrr_inr"] for t in tenants), 2)
    total_rev = round(sum(t["total_revenue_inr"] for t in tenants), 2)
    total_cogs = round(sum(t["authoritative_operating_cogs_inr"] for t in tenants) + platform_overhead_inr, 2)
    weekly_run_rate = round(total_mrr / 4.33, 2)
    return {
        "totals": {
            "tenants": len(tenants),
            "mrr_inr": total_mrr,
            "arr_inr": round(total_mrr * 12, 2),
            "weekly_revenue_run_rate_inr": weekly_run_rate,
            "weekly_revenue_target_inr": 50000.0,
            "target_attainment_pct": round((weekly_run_rate / 50000.0) * 100, 1),
            "total_revenue_inr": total_rev,
            "platform_overhead_inr": platform_overhead_inr,
            "total_cogs_inr": total_cogs,
            "portfolio_gross_margin_pct": (
                round(((total_rev - total_cogs) / total_rev) * 100, 1) if total_rev > 0 else None
            ),
            "tenants_with_cost_alerts": sum(1 for t in tenants if t["cost_alerts"]),
        },
        "tenants": tenants,
        "recent_costs": [
            {**asdict(c), "recorded_at": c.recorded_at.isoformat()}
            for c in billing.list_provider_costs(limit=50)
        ],
    }


class ApiSubscriptionUpsertRequest(BaseModel):
    vendor_name: str = Field(min_length=1, max_length=120)
    service_category: str = Field(min_length=1, max_length=60)
    plan_name: str = Field(default="", max_length=120)
    billing_cycle: ApiBillingCycle = "monthly"
    currency: CurrencyCode = "INR"
    amount_original: float = Field(default=0.0, ge=0)
    fx_rate_to_inr: float = Field(default=1.0, gt=0)
    credit_balance_inr: float = Field(default=0.0, ge=0)
    low_credit_threshold_inr: float = Field(default=0.0, ge=0)
    next_renewal_date: str = Field(default="", max_length=20)
    auto_renew: bool = True
    status: ApiSubscriptionStatus = "active"
    owner_email: str = Field(default="", max_length=160)
    notes: str = Field(default="", max_length=500)


class FinanceBudgetUpsertRequest(BaseModel):
    budget_month: str = Field(pattern=r"^\d{4}-\d{2}$")
    cost_category: str = Field(min_length=1, max_length=60)
    budget_inr: float = Field(ge=0)
    warn_threshold_pct: int = Field(default=80, ge=1, le=100)
    notes: str = Field(default="", max_length=500)


@router.get("/api/v1/admin/finance", dependencies=[Depends(require_superadmin)])
def admin_finance_overview(
    settings: SettingsDep,
    billing: BillingStorageDep,
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
) -> dict[str, Any]:
    target_month = month or datetime.now(UTC).strftime("%Y-%m")
    clients = list_client_configs(settings.client_configs_dir, database_url=settings.database_url)
    mrr_inr = 0.0
    for cfg in clients:
        billing.get_or_create_subscription(cfg.client_id, billing_email=cfg.agency.agent_email)
        summary = billing.get_client_usage_summary(cfg.client_id)
        if summary["subscription"]["status"] in ("active", "trialing"):
            mrr_inr += float(summary["subscription"]["monthly_price_inr"])
    mrr_inr = round(mrr_inr, 2)

    all_invoices = billing.list_invoices(limit=500)
    collected_all_time = round(
        sum(float(inv.total_inr) for inv in all_invoices if inv.status == "paid"), 2
    )
    collected_month = round(
        sum(
            float(inv.total_inr)
            for inv in all_invoices
            if inv.status == "paid" and inv.created_at.strftime("%Y-%m") == target_month
        ),
        2,
    )
    pending_receivables = round(
        sum(float(inv.total_inr) for inv in all_invoices if inv.status in ("issued", "draft")), 2
    )

    api_subs = billing.list_api_subscriptions()
    serialized_api_subs = []
    api_monthly_run_rate = 0.0
    total_api_credits = 0.0
    low_credit_alerts = 0
    committed_by_cat: dict[str, float] = {}
    for sub in api_subs:
        is_active = sub.status in ("active", "trial")
        low_credit = (
            is_active
            and sub.low_credit_threshold_inr > 0
            and sub.credit_balance_inr <= sub.low_credit_threshold_inr
        )
        if is_active:
            api_monthly_run_rate += float(sub.monthly_equivalent_inr)
            total_api_credits += float(sub.credit_balance_inr)
            committed_by_cat[sub.service_category] = (
                committed_by_cat.get(sub.service_category, 0.0) + float(sub.monthly_equivalent_inr)
            )
        if low_credit:
            low_credit_alerts += 1
        d = asdict(sub)
        d["updated_at"] = sub.updated_at.isoformat()
        d["low_credit_alert"] = low_credit
        serialized_api_subs.append(d)

    all_costs = billing.list_provider_costs(limit=500)
    month_costs = [
        c
        for c in all_costs
        if c.period_end.startswith(target_month)
        or c.period_start.startswith(target_month)
        or c.recorded_at.strftime("%Y-%m") == target_month
    ]
    spend_by_cat: dict[str, float] = {}
    month_recorded_spend = 0.0
    for c in month_costs:
        amt = float(c.amount_inr)
        month_recorded_spend += amt
        spend_by_cat[c.cost_category] = spend_by_cat.get(c.cost_category, 0.0) + amt
    month_recorded_spend = round(month_recorded_spend, 2)

    budgets = billing.list_finance_budgets(budget_month=target_month)
    enriched_budgets = []
    total_budget_inr = 0.0
    over_budget_count = 0
    warn_budget_count = 0
    all_cat_budget = next((b for b in budgets if b.cost_category == "all"), None)
    for b in budgets:
        actual = (
            month_recorded_spend
            if b.cost_category == "all"
            else round(spend_by_cat.get(b.cost_category, 0.0), 2)
        )
        committed = (
            round(api_monthly_run_rate, 2)
            if b.cost_category == "all"
            else round(committed_by_cat.get(b.cost_category, 0.0), 2)
        )
        util_pct = round((actual / b.budget_inr) * 100, 1) if b.budget_inr > 0 else 0.0
        if b.budget_inr > 0 and util_pct >= 100.0:
            state = "over_budget"
            over_budget_count += 1
        elif b.budget_inr > 0 and util_pct >= float(b.warn_threshold_pct):
            state = "warning"
            warn_budget_count += 1
        else:
            state = "healthy"
        if b.cost_category != "all":
            total_budget_inr += float(b.budget_inr)
        enriched_budgets.append(
            {
                "id": b.id,
                "budget_month": b.budget_month,
                "cost_category": b.cost_category,
                "budget_inr": float(b.budget_inr),
                "warn_threshold_pct": b.warn_threshold_pct,
                "notes": b.notes,
                "actual_spend_inr": actual,
                "committed_api_mrr_inr": committed,
                "remaining_inr": round(float(b.budget_inr) - actual, 2),
                "utilization_pct": util_pct,
                "status": state,
                "updated_at": b.updated_at.isoformat(),
            }
        )

    effective_total_budget = (
        float(all_cat_budget.budget_inr) if all_cat_budget is not None else round(total_budget_inr, 2)
    )
    budget_util_pct = (
        round((month_recorded_spend / effective_total_budget) * 100, 1)
        if effective_total_budget > 0
        else None
    )

    return {
        "month": target_month,
        "summary": {
            "mrr_inr": mrr_inr,
            "arr_inr": round(mrr_inr * 12, 2),
            "collected_all_time_inr": collected_all_time,
            "collected_month_inr": collected_month,
            "pending_receivables_inr": pending_receivables,
            "api_monthly_run_rate_inr": round(api_monthly_run_rate, 2),
            "total_api_credits_inr": round(total_api_credits, 2),
            "low_credit_alerts_count": low_credit_alerts,
            "month_recorded_spend_inr": month_recorded_spend,
            "total_budget_inr": round(effective_total_budget, 2),
            "budget_utilization_pct": budget_util_pct,
            "over_budget_count": over_budget_count,
            "warn_budget_count": warn_budget_count,
            "net_cashflow_month_inr": round(collected_month - month_recorded_spend, 2),
            "net_operating_run_rate_inr": round(mrr_inr - api_monthly_run_rate, 2),
        },
        "api_subscriptions": serialized_api_subs,
        "budgets": enriched_budgets,
        "recent_costs": [
            {**asdict(c), "recorded_at": c.recorded_at.isoformat()} for c in all_costs[:200]
        ],
        "invoices": [_serialize_invoice(inv) for inv in all_invoices[:100]],
    }


@router.post("/api/v1/admin/api-subscriptions", status_code=201, dependencies=[Depends(require_superadmin)])
def admin_create_api_subscription(
    payload: ApiSubscriptionUpsertRequest,
    billing: BillingStorageDep,
) -> dict[str, Any]:
    rec = billing.upsert_api_subscription(
        vendor_name=payload.vendor_name,
        service_category=payload.service_category,
        plan_name=payload.plan_name,
        billing_cycle=payload.billing_cycle,
        currency=payload.currency,
        amount_original=payload.amount_original,
        fx_rate_to_inr=payload.fx_rate_to_inr,
        credit_balance_inr=payload.credit_balance_inr,
        low_credit_threshold_inr=payload.low_credit_threshold_inr,
        next_renewal_date=payload.next_renewal_date,
        auto_renew=payload.auto_renew,
        status=payload.status,
        owner_email=payload.owner_email,
        notes=payload.notes,
    )
    return {"subscription": {**asdict(rec), "updated_at": rec.updated_at.isoformat()}}


@router.put("/api/v1/admin/api-subscriptions/{sub_id}", dependencies=[Depends(require_superadmin)])
def admin_update_api_subscription(
    sub_id: str,
    payload: ApiSubscriptionUpsertRequest,
    billing: BillingStorageDep,
) -> dict[str, Any]:
    rec = billing.upsert_api_subscription(
        sub_id=sub_id,
        vendor_name=payload.vendor_name,
        service_category=payload.service_category,
        plan_name=payload.plan_name,
        billing_cycle=payload.billing_cycle,
        currency=payload.currency,
        amount_original=payload.amount_original,
        fx_rate_to_inr=payload.fx_rate_to_inr,
        credit_balance_inr=payload.credit_balance_inr,
        low_credit_threshold_inr=payload.low_credit_threshold_inr,
        next_renewal_date=payload.next_renewal_date,
        auto_renew=payload.auto_renew,
        status=payload.status,
        owner_email=payload.owner_email,
        notes=payload.notes,
    )
    return {"subscription": {**asdict(rec), "updated_at": rec.updated_at.isoformat()}}


@router.delete("/api/v1/admin/api-subscriptions/{sub_id}", dependencies=[Depends(require_superadmin)])
def admin_delete_api_subscription(
    sub_id: str,
    billing: BillingStorageDep,
) -> dict[str, Any]:
    if not billing.delete_api_subscription(sub_id):
        raise HTTPException(status_code=404, detail="API subscription not found.")
    return {"deleted": True, "id": sub_id}


@router.put("/api/v1/admin/budgets", dependencies=[Depends(require_superadmin)])
def admin_upsert_budget(
    payload: FinanceBudgetUpsertRequest,
    billing: BillingStorageDep,
) -> dict[str, Any]:
    rec = billing.upsert_finance_budget(
        budget_month=payload.budget_month,
        cost_category=payload.cost_category,
        budget_inr=payload.budget_inr,
        warn_threshold_pct=payload.warn_threshold_pct,
        notes=payload.notes,
    )
    return {"budget": {**asdict(rec), "updated_at": rec.updated_at.isoformat()}}


@router.delete("/api/v1/admin/budgets/{budget_id}", dependencies=[Depends(require_superadmin)])
def admin_delete_budget(
    budget_id: str,
    billing: BillingStorageDep,
) -> dict[str, Any]:
    if not billing.delete_finance_budget(budget_id):
        raise HTTPException(status_code=404, detail="Budget not found.")
    return {"deleted": True, "id": budget_id}


@router.delete("/api/v1/admin/costs/{cost_id}", dependencies=[Depends(require_superadmin)])
def admin_delete_provider_cost(
    cost_id: str,
    billing: BillingStorageDep,
) -> dict[str, Any]:
    if not billing.delete_provider_cost(cost_id):
        raise HTTPException(status_code=404, detail="Cost entry not found.")
    return {"deleted": True, "id": cost_id}
