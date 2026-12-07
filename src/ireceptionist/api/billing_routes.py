"""Usage metering, quota status, and plan subscription management routes."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ireceptionist.api.auth_routes import (
    SessionCtxDep,
    SettingsDep,
    _require_client_admin,
    require_client_access,
    require_superadmin,
)
from ireceptionist.config import ClientConfigNotFoundError, list_client_configs, load_client_config
from ireceptionist.integrations.billing_storage import (
    BillingCycle,
    BillingStorage,
    OveragePolicy,
    PlanCode,
    SubscriptionStatus,
)
from ireceptionist.settings import AppSettings, get_settings


@lru_cache(maxsize=4)
def _cached_billing_storage(database_url: str, sqlite_path: str) -> BillingStorage:
    return BillingStorage(database_url=database_url, sqlite_path=sqlite_path)


def get_billing_storage(settings: Annotated[AppSettings, Depends(get_settings)]) -> BillingStorage:
    sqlite_path = "" if settings.app_env == "test" else str(settings.sqlite_db_path)
    return _cached_billing_storage(settings.database_url, sqlite_path)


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
    whatsapp_sent: bool,
    sms_sent: bool,
    provider: str = "dry_run",
) -> None:
    """Record idempotent notification usage events for WhatsApp and SMS dispatches."""
    if whatsapp_sent:
        billing.record_usage_event(
            client_id=client_id,
            metric_type="whatsapp_msg",
            quantity=1.0,
            idempotency_key=f"notif:{booking_id}:whatsapp",
            metadata={"booking_id": booking_id, "provider": provider},
        )
    if sms_sent:
        billing.record_usage_event(
            client_id=client_id,
            metric_type="sms_msg",
            quantity=1.0,
            idempotency_key=f"notif:{booking_id}:sms",
            metadata={"booking_id": booking_id, "provider": provider},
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
        cfg = load_client_config(client_id, settings.client_configs_dir)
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
        load_client_config(client_id, settings.client_configs_dir)
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if payload.status is not None and settings.auth_mode.lower() == "enforced":
        if ctx.user is None or ctx.user.global_role != "superadmin":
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
def record_call_usage_endpoint(
    client_id: str,
    payload: RecordCallUsageRequest,
    settings: SettingsDep,
    billing: BillingStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    require_client_access(client_id, settings, ctx)
    try:
        load_client_config(client_id, settings.client_configs_dir)
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    event = billing.record_call_duration(
        client_id=client_id,
        call_session_id=payload.call_session_id,
        duration_seconds=payload.duration_seconds,
    )
    return {
        "recorded": event is not None,
        "idempotency_key": f"voice:{payload.call_session_id}",
        "summary": billing.get_client_usage_summary(client_id),
    }


@router.get("/api/v1/admin/usage", dependencies=[Depends(require_superadmin)])
def admin_usage_overview(
    settings: SettingsDep,
    billing: BillingStorageDep,
) -> dict[str, Any]:
    clients = list_client_configs(settings.client_configs_dir)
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
    }
