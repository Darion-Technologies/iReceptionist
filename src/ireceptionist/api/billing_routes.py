"""Usage metering, quota status, and plan subscription management routes."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from datetime import UTC, datetime
from functools import lru_cache
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from ireceptionist.api.auth_routes import (
    SessionCtxDep,
    SettingsDep,
    _require_client_admin,
    require_client_access,
    require_superadmin,
)
from ireceptionist.api.deps import OperationsStorageDep, StorageDep
from ireceptionist.config import (
    ClientConfigNotFoundError,
    list_client_configs,
    load_client_config,
)
from ireceptionist.integrations.billing_storage import (
    BillingCycle,
    BillingStorage,
    CostCategory,
    CostSource,
    InvoiceRecord,
    OveragePolicy,
    PaymentReconciliationRequired,
    PlanCode,
    RazorpayCharge,
    SubscriptionStatus,
)
from ireceptionist.integrations.messaging import MessagingDispatcher
from ireceptionist.integrations.razorpay_client import (
    create_razorpay_subscription,
    is_razorpay_configured,
    render_gst_invoice_html,
    render_gst_invoice_pdf,
    verify_razorpay_signature,
)
from ireceptionist.settings import (
    AppSettings,
    get_settings,
    resolve_runtime_storage_args,
)


@lru_cache(maxsize=4)
def _cached_billing_storage(database_url: str, sqlite_path: str) -> BillingStorage:
    return BillingStorage(database_url=database_url, sqlite_path=sqlite_path)


def get_billing_storage(settings: Annotated[AppSettings, Depends(get_settings)]) -> BillingStorage:
    db_url, sqlite_path = resolve_runtime_storage_args(settings)
    return _cached_billing_storage(db_url, sqlite_path)


get_billing_storage.cache_clear = _cached_billing_storage.cache_clear  # type: ignore[attr-defined]
BillingStorageDep = Annotated[BillingStorage, Depends(get_billing_storage)]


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
    billing.get_or_create_subscription(client_id, billing_email=cfg.agency.agent_email)
    return billing.get_client_usage_summary(client_id)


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

    if (
        payload.status is not None
        and settings.auth_mode.lower() == "enforced"
        and (ctx.user is None or ctx.user.global_role != "superadmin")
    ):
        raise HTTPException(
            status_code=403,
            detail="Only Superadmins can alter subscription lifecycle status directly.",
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
    return MessagingDispatcher(
        provider=settings.messaging_provider,
        twilio_account_sid=settings.twilio_account_sid,
        twilio_auth_token=settings.twilio_auth_token,
        twilio_whatsapp_from=settings.twilio_whatsapp_from,
        twilio_sms_from=settings.twilio_sms_from,
        gupshup_api_key=settings.gupshup_api_key,
        gupshup_app_name=settings.gupshup_app_name,
        gupshup_source_number=settings.gupshup_source_number,
    )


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


@router.get("/api/v1/admin/usage", dependencies=[Depends(require_superadmin)])
def admin_usage_overview(
    settings: SettingsDep,
    billing: BillingStorageDep,
) -> dict[str, Any]:
    clients = list_client_configs(settings.client_configs_dir, database_url=settings.database_url)
    rows: list[dict[str, Any]] = []
    total_mrr = 0.0
    total_overage = 0.0
    total_minutes = 0
    for cfg in clients:
        billing.get_or_create_subscription(cfg.client_id, billing_email=cfg.agency.agent_email)
        s = billing.get_client_usage_summary(cfg.client_id)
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
        "invoices": [_serialize_invoice(inv) for inv in billing.list_invoices(limit=30)],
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
        "razorpay_configured": is_razorpay_configured(settings),
        "invoices": [_serialize_invoice(inv) for inv in billing.list_invoices(client_id=client_id)],
    }


class CheckoutRequest(BaseModel):
    plan_code: PlanCode = "growth"
    billing_cycle: BillingCycle = "monthly"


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
    try:
        checkout = await create_razorpay_subscription(
            client_id=client_id,
            plan_code=payload.plan_code,
            billing_cycle=payload.billing_cycle,
            customer_email=sub.billing_email or cfg.agency.agent_email,
            settings=settings,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    sub = billing.update_subscription(
        client_id,
        plan_code=payload.plan_code,
        billing_cycle=payload.billing_cycle,
    )
    is_sandbox = checkout["mode"] == "sandbox"
    billing.attach_razorpay_subscription(
        client_id=client_id,
        customer_id=checkout["customer_id"],
        subscription_id=checkout["subscription_id"],
        status="active" if is_sandbox else sub.status,
    )
    invoice_dict = None
    if is_sandbox:
        summary = billing.get_client_usage_summary(client_id)
        subtotal = float(summary["subscription"]["cycle_price_inr"])
        inv = billing.create_invoice(
            client_id=client_id,
            subtotal_inr=subtotal,
            status="issued",
        )
        invoice_dict = _serialize_invoice(inv)
    return {
        **checkout,
        "invoice": invoice_dict,
        "summary": billing.get_client_usage_summary(client_id),
    }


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
    inv = billing.create_invoice(client_id=client_id, subtotal_inr=subtotal, status="issued")
    return _serialize_invoice(inv)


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
    inv = billing.mark_invoice_paid(invoice_id, razorpay_payment_id=f"manual_{invoice_id[:8]}")
    if inv is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    billing.update_subscription(inv.client_id, status="active")
    return _serialize_invoice(inv)


@router.post("/api/v1/billing/webhooks/razorpay")
async def razorpay_webhook(
    request: Request,
    settings: SettingsDep,
    billing: BillingStorageDep,
) -> dict[str, Any]:
    body_bytes = await request.body()
    secret = settings.razorpay_webhook_secret.strip()
    if not secret:
        raise HTTPException(status_code=503, detail="RAZORPAY_WEBHOOK_SECRET is not configured.")
    if not verify_razorpay_signature(body_bytes, request.headers.get("X-Razorpay-Signature", ""), secret):
        raise HTTPException(status_code=401, detail="Invalid Razorpay webhook signature.")

    def object_fields(value: Any) -> dict[str, Any]:
        return value if isinstance(value, dict) else {}

    try:
        event_data = object_fields(json.loads(body_bytes))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Invalid webhook JSON payload.") from exc

    event_name = str(event_data.get("event", ""))
    statuses: dict[str, SubscriptionStatus] = {
        "subscription.activated": "active",
        "subscription.charged": "active",
        "subscription.pending": "past_due",
        "subscription.halted": "paused",
        "subscription.paused": "paused",
        "subscription.resumed": "active",
        "subscription.cancelled": "cancelled",
        "subscription.completed": "cancelled",
    }
    if event_name not in statuses:
        return {"received": True, "ignored": True, "reason": "unhandled_event"}

    payload = object_fields(event_data.get("payload"))
    sub_entity = object_fields(object_fields(payload.get("subscription")).get("entity"))
    pay_entity = object_fields(object_fields(payload.get("payment")).get("entity"))
    subscription_id = sub_entity.get("id")
    event_time = event_data.get("created_at")
    if not isinstance(subscription_id, str) or not subscription_id or type(event_time) is not int or event_time <= 0:
        raise HTTPException(status_code=400, detail="Razorpay event is missing its subscription or timestamp.")
    if settings.app_env.lower() == "production":
        merchant = settings.razorpay_account_id.strip()
        if not merchant or not settings.razorpay_key_id.strip().startswith("rzp_live_"):
            raise HTTPException(status_code=503, detail="Live Razorpay merchant configuration is required.")
        if event_data.get("account_id") != merchant or subscription_id.startswith("sub_sandbox_"):
            raise HTTPException(status_code=401, detail="Razorpay event is outside the live merchant account.")

    charge = None
    event_id = request.headers.get("X-Razorpay-Event-Id", "").strip()
    event_key = f"rzp:{event_id or hashlib.sha256(body_bytes).hexdigest()}"
    if event_name == "subscription.charged":
        payment_id = pay_entity.get("id")
        amount = pay_entity.get("amount")
        current_start = sub_entity.get("current_start")
        current_end = sub_entity.get("current_end")
        if (
            not isinstance(payment_id, str) or not payment_id
            or pay_entity.get("status") != "captured" or pay_entity.get("currency") != "INR"
            or pay_entity.get("subscription_id", subscription_id) != subscription_id
            or type(amount) is not int or amount <= 0
            or type(current_start) is not int or type(current_end) is not int
            or current_start <= 0 or current_end <= current_start
        ):
            raise HTTPException(status_code=400, detail="Valid INR capture, amount and billing period are required.")
        try:
            charge = RazorpayCharge(
                payment_id=payment_id, amount_minor=amount,
                period_start=datetime.fromtimestamp(current_start, UTC).date().isoformat(),
                period_end=datetime.fromtimestamp(current_end, UTC).date().isoformat(),
            )
        except (OverflowError, OSError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="Invalid Razorpay billing period.") from exc
        event_key = f"rzp:payment:{payment_id}"

    try:
        client_id, outcome = billing.apply_razorpay_event(
            subscription_id=subscription_id, event_key=event_key, event_name=event_name,
            event_created_at=event_time, status=statuses[event_name], charge=charge,
        )
    except PaymentReconciliationRequired as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if outcome == "unknown_subscription":
        raise HTTPException(status_code=409, detail="Razorpay subscription needs a local mapping.")
    result = {"received": True, "event": event_name, "client_id": client_id}
    if outcome == "duplicate":
        result["duplicate"] = True
    return result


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

    calls = storage.list_call_sessions(client_id=client_id)
    leads = storage.list_leads(client_id=client_id)
    bookings = storage.list_bookings(client_id=client_id)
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
