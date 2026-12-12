"""Telephony inbound webhook routes for Plivo and Exotel SIP bridging."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from ireceptionist.api.auth_routes import (
    SessionCtxDep,
    _require_client_admin,
    require_client_access,
    require_superadmin,
)
from ireceptionist.api.deps import (
    AuthStorageDep,
    BillingStorageDep,
    OperationsStorageDep,
    SettingsDep,
    StorageDep,
    TelephonyStorageDep,
    WhatsAppStorageDep,
)
from ireceptionist.api.rate_limit import get_client_ip, shared_rate_limiter
from ireceptionist.api.telephony import (
    build_exotel_sip_payload,
    build_plivo_failover_xml,
    build_plivo_hangup_xml,
    build_plivo_outbound_sip_xml,
    build_plivo_sip_xml,
    verify_exotel_signature,
    verify_plivo_signature,
)
from ireceptionist.config import (
    ClientConfig,
    ClientConfigNotFoundError,
    DuplicateDIDError,
    UnknownDIDError,
    load_client_config,
    normalize_did,
    resolve_client_by_did,
    save_client_config,
)
from ireceptionist.integrations import call_connections as cc
from ireceptionist.integrations.billing_storage import PLAN_CATALOG, BillingStorage
from ireceptionist.integrations.messaging import MessagingDispatcher
from ireceptionist.integrations.telephony_provisioning import (
    PlivoProvisioningError,
    buy_and_bind_plivo_number,
    check_livekit_sip_health,
    place_plivo_outbound_call,
    search_plivo_available_numbers,
    sync_plivo_numbers,
    trigger_plivo_test_call,
)
from ireceptionist.integrations.telephony_storage import (
    DIDConflictError,
    DIDQuotaExceededError,
    NoAvailableDIDError,
    OutboundCallStatus,
    TelephonyPoolError,
    TelephonyStorage,
    format_e164,
)
from ireceptionist.settings import AppSettings

router = APIRouter()


def _effective_webhook_url(request: Request, settings: AppSettings) -> str:
    raw_url = str(request.url).split("?")[0]
    if settings.trust_proxy_headers:
        proto = request.headers.get("X-Forwarded-Proto", "").split(",")[0].strip()
        host = request.headers.get("X-Forwarded-Host", "").split(",")[0].strip()
        if proto and host:
            return f"{proto}://{host}{request.url.path}"
        if proto and raw_url.startswith("http://") and proto == "https":
            return "https://" + raw_url[len("http://") :]
    return raw_url


def _resolve_inbound_target(
    called_did: str,
    settings: AppSettings,
    telephony_store: TelephonyStorage,
    *,
    is_prod: bool,
) -> tuple[str, ClientConfig, str | None, bool]:
    sip_uri = settings.livekit_sip_trunk_uri
    if not sip_uri:
        raise HTTPException(
            status_code=503,
            detail="LIVEKIT_SIP_TRUNK_URI is not configured.",
        )
    pool_route = telephony_store.resolve_did_route(called_did)
    if pool_route is not None:
        try:
            config = load_client_config(
                pool_route.client_id,
                settings.client_configs_dir,
                database_url=settings.database_url,
            )
            telephony_store.mark_webhook_verified(called_did)
            return sip_uri, config, pool_route.branch_id, True
        except ClientConfigNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
    try:
        config = resolve_client_by_did(
            called_did,
            settings.client_configs_dir,
            settings.active_client_id,
            allow_fallback=not is_prod,
            database_url=settings.database_url,
        )
    except DuplicateDIDError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (UnknownDIDError, ClientConfigNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return sip_uri, config, None, False


def _should_route_to_failover(client_id: str, billing: BillingStorage) -> bool:
    try:
        summary = billing.get_client_usage_summary(client_id)
        return bool((summary.get("usage") or {}).get("should_failover"))
    except (RuntimeError, ValueError, OSError):
        return False


def _verify_plivo_webhook_or_raise(request: Request, settings: AppSettings) -> None:
    plivo_sig = request.headers.get("X-Plivo-Signature-V2", "")
    plivo_nonce = request.headers.get("X-Plivo-Signature-V2-Nonce", "")
    is_prod = settings.app_env.lower() == "production"
    strict_webhooks = is_prod or settings.auth_mode.lower() == "enforced"
    if strict_webhooks and not settings.plivo_auth_token.strip():
        raise HTTPException(
            status_code=503,
            detail="PLIVO_AUTH_TOKEN is not configured for webhook verification.",
        )
    if strict_webhooks or settings.plivo_auth_token.strip():
        req_url = _effective_webhook_url(request, settings)
        if not verify_plivo_signature(
            request_url=req_url,
            nonce=plivo_nonce,
            signature=plivo_sig,
            auth_token=settings.plivo_auth_token,
        ):
            raise HTTPException(status_code=401, detail="Invalid Plivo webhook signature.")


def is_within_calling_hours(
    timezone_name: str,
    start_hour: int,
    end_hour: int,
    *,
    now_utc: datetime | None = None,
) -> bool:
    """Return True if local time in `timezone_name` falls within `[start_hour, end_hour)`."""
    try:
        tz = ZoneInfo((timezone_name or "").strip() or "Asia/Kolkata")
    except ZoneInfoNotFoundError:
        tz = ZoneInfo("Asia/Kolkata")
    local_now = (now_utc or datetime.now(UTC)).astimezone(tz)
    return start_hour <= local_now.hour < end_hour


def _map_plivo_status(
    call_status: str,
    event: str,
    hangup_cause: str,
    duration_sec: int,
) -> OutboundCallStatus:
    raw = (call_status or event or "").strip().lower().replace("_", "-")
    cause = (hangup_cause or "").strip().upper()
    if raw in {"ringing", "early"}:
        return "ringing"
    if raw in {"in-progress", "answered"}:
        return "in_progress"
    if raw == "busy" or cause == "USER_BUSY":
        return "busy"
    if raw in {"no-answer", "timeout"} or cause in {"NO_ANSWER", "NO_USER_RESPONSE"}:
        return "no_answer"
    if raw in {"cancel", "cancelled"} or cause == "ORIGINATOR_CANCEL":
        return "cancelled"
    if raw == "failed" or cause in {"CALL_REJECTED", "UNALLOCATED_NUMBER", "NORMAL_TEMPORARY_FAILURE"}:
        return "failed"
    if raw == "completed":
        return "completed"
    return "completed" if duration_sec > 0 else "failed"


@router.post("/telephony/plivo/inbound")
def plivo_inbound_webhook(
    request: Request,
    settings: SettingsDep,
    storage: StorageDep,
    telephony_store: TelephonyStorageDep,
    billing_store: BillingStorageDep,
    From: str = Form(default=""),
    To: str = Form(default=""),
    CallUUID: str = Form(default=""),
) -> Response:
    _verify_plivo_webhook_or_raise(request, settings)
    is_prod = settings.app_env.lower() == "production"

    called_did = To.strip() if is_prod else (To.strip() or settings.plivo_did_number)
    sip_uri, config, branch_id, from_pool = _resolve_inbound_target(
        called_did, settings, telephony_store, is_prod=is_prod
    )

    room_name = f"plivo-{CallUUID or uuid4().hex[:12]}"
    meta: dict[str, Any] = {"call_uuid": CallUUID}
    if branch_id:
        meta["branch_id"] = branch_id
    storage.create_call_session(
        client_id=config.client_id,
        room_name=room_name,
        caller_number=From,
        called_did=called_did,
        telephony_provider="plivo",
        metadata=meta,
    )
    if _should_route_to_failover(config.client_id, billing_store):
        failover_phone = config.agency.failover_agent_phone.strip()
        caller_norm = normalize_did(From)
        failover_norm = normalize_did(failover_phone)
        # Prevent infinite call-forwarding loop if caller is the failover line itself.
        target_phone = "" if (caller_norm and failover_norm and caller_norm == failover_norm) else failover_phone
        failover_xml = build_plivo_failover_xml(
            failover_phone=target_phone,
            caller_id=From or called_did,
        )
        return Response(content=failover_xml, media_type="application/xml")

    sip_headers: dict[str, str] | None = None
    if from_pool or branch_id:
        sip_headers = {
            "X-Called-DID": called_did,
            "X-Client-ID": config.client_id,
        }
        if branch_id:
            sip_headers["X-Branch-ID"] = branch_id
    xml_body = build_plivo_sip_xml(
        sip_uri=sip_uri,
        caller_id=From or called_did,
        sip_headers=sip_headers,
    )
    return Response(content=xml_body, media_type="application/xml")


@router.post("/telephony/plivo/outbound/{outbound_id}")
def plivo_outbound_webhook(
    outbound_id: str,
    request: Request,
    settings: SettingsDep,
    telephony_store: TelephonyStorageDep,
    billing_store: BillingStorageDep,
    CallUUID: str = Form(default=""),
) -> Response:
    _verify_plivo_webhook_or_raise(request, settings)
    record = telephony_store.get_outbound_call(outbound_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Outbound call record not found.")

    sip_uri = settings.livekit_sip_trunk_uri.strip()
    if not sip_uri:
        raise HTTPException(status_code=503, detail="LIVEKIT_SIP_TRUNK_URI is not configured.")

    if _should_route_to_failover(record.client_id, billing_store):
        telephony_store.update_outbound_call(
            record.id,
            status="failed",
            plivo_call_uuid=CallUUID or record.plivo_call_uuid,
            error_detail="billing_failover",
        )
        return Response(content=build_plivo_hangup_xml(), media_type="application/xml")

    telephony_store.update_outbound_call(
        record.id,
        status="in_progress",
        plivo_call_uuid=CallUUID or record.plivo_call_uuid,
    )
    xml_body = build_plivo_outbound_sip_xml(
        sip_uri=sip_uri,
        caller_id=record.to_phone or record.from_did,
        outbound_id=record.id,
        client_id=record.client_id,
        called_did=record.from_did,
        branch_id=record.branch_id,
        time_limit=settings.outbound_default_time_limit_seconds,
    )
    return Response(content=xml_body, media_type="application/xml")


@router.post("/telephony/plivo/outbound/{outbound_id}/status")
async def plivo_outbound_status_webhook(
    outbound_id: str,
    request: Request,
    settings: SettingsDep,
    telephony_store: TelephonyStorageDep,
    ops_store: OperationsStorageDep,
    wa_store: WhatsAppStorageDep,
    CallUUID: str = Form(default=""),
    CallStatus: str = Form(default=""),
    Event: str = Form(default=""),
    HangupCause: str = Form(default=""),
    Duration: str = Form(default="0"),
) -> dict[str, Any]:
    _verify_plivo_webhook_or_raise(request, settings)
    record = telephony_store.get_outbound_call(outbound_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Outbound call record not found.")

    try:
        dur_sec = max(0, int(float(Duration or 0)))
    except ValueError:
        dur_sec = 0
    mapped_status = _map_plivo_status(CallStatus, Event, HangupCause, dur_sec)
    was_terminal = record.status in {"completed", "no_answer", "busy", "failed", "cancelled"}

    updated = telephony_store.update_outbound_call(
        record.id,
        status=mapped_status,
        plivo_call_uuid=CallUUID or record.plivo_call_uuid,
        hangup_cause=HangupCause or record.hangup_cause,
        duration_seconds=dur_sec if dur_sec > 0 else record.duration_seconds,
    )

    fallback_sent = False
    if not was_terminal and mapped_status in {"no_answer", "busy", "failed"}:
        if record.fallback_to_messaging and record.fallback_message.strip():
            dispatcher = MessagingDispatcher.for_tenant(
                record.client_id, settings, whatsapp_store=wa_store
            )
            fallback_sent = await dispatcher.send_system_alert(
                recipient_phone=record.to_phone,
                message=record.fallback_message,
            )
        if record.workflow_run_id:
            ops_store.record_outcome_evidence(
                client_id=record.client_id,
                opportunity_id=record.opportunity_id or None,
                workflow_run_id=record.workflow_run_id,
                stage="provider_accepted" if fallback_sent else "action_attempted",
                evidence_source="provider_webhook",
                confidence="medium" if fallback_sent else "low",
                attribution_key=f"outbound_status:{record.id}:{mapped_status}",
                provenance={
                    "outbound_call_id": record.id,
                    "call_status": mapped_status,
                    "hangup_cause": HangupCause,
                    "fallback_messaging_sent": fallback_sent,
                },
            )

    return {
        "ok": True,
        "outbound_id": record.id,
        "status": updated.status if updated else mapped_status,
        "fallback_sent": fallback_sent,
    }


@router.post("/telephony/exotel/inbound")
def exotel_inbound_webhook(
    request: Request,
    settings: SettingsDep,
    storage: StorageDep,
    telephony_store: TelephonyStorageDep,
    From: str = Query(default=""),
    To: str = Query(default=""),
    CallSid: str = Query(default=""),
    token: str = Query(default=""),
) -> dict[str, str]:
    exo_sig = request.headers.get("X-Exotel-Signature", "")
    is_prod = settings.app_env.lower() == "production"
    strict_webhooks = is_prod or settings.auth_mode.lower() == "enforced"
    if strict_webhooks and not settings.exotel_api_token.strip():
        raise HTTPException(
            status_code=503,
            detail="EXOTEL_API_TOKEN is not configured for webhook verification.",
        )
    if strict_webhooks or settings.exotel_api_token.strip():
        payload_str = f"CallSid={CallSid}&From={From}&To={To}"
        if not verify_exotel_signature(
            payload_str=payload_str,
            signature=exo_sig,
            token_param=token,
            api_token=settings.exotel_api_token,
        ):
            raise HTTPException(status_code=401, detail="Invalid Exotel webhook signature.")

    called_did = To.strip() if is_prod else (To.strip() or settings.exotel_did_number)
    sip_uri, config, branch_id, _from_pool = _resolve_inbound_target(
        called_did, settings, telephony_store, is_prod=is_prod
    )

    room_name = f"exotel-{CallSid or uuid4().hex[:12]}"
    meta: dict[str, Any] = {"call_sid": CallSid}
    if branch_id:
        meta["branch_id"] = branch_id
    storage.create_call_session(
        client_id=config.client_id,
        room_name=room_name,
        caller_number=From,
        called_did=called_did,
        telephony_provider="exotel",
        metadata=meta,
    )
    return build_exotel_sip_payload(
        sip_uri=sip_uri,
        caller_number=From,
        called_did=called_did,
        call_sid=CallSid,
    )


class ManualNumberRequest(BaseModel):
    e164_number: str = Field(min_length=7, max_length=24)
    provider: str = Field(default="plivo", max_length=24)
    city: str = Field(default="", max_length=80)
    country: str = Field(default="IN", max_length=4)
    monthly_cost_inr: float = Field(default=0.0, ge=0.0)


class BuyPlivoNumberRequest(BaseModel):
    number: str = Field(min_length=7, max_length=24)
    city: str = Field(default="", max_length=80)


class ClaimNumberRequest(BaseModel):
    e164_number: str = Field(default="", max_length=24)
    branch_id: str | None = Field(default=None, max_length=64)
    city: str = Field(default="", max_length=80)
    allow_quarantined: bool = False


class ReleaseNumberRequest(BaseModel):
    e164_number: str = Field(min_length=7, max_length=24)
    force_immediate: bool = False


class TestCallRequest(BaseModel):
    to_phone: str = Field(default="", max_length=24)
    from_did: str = Field(default="", max_length=24)
    place_live_call: bool = False


class OutboundCallRequest(BaseModel):
    to_phone: str = Field(min_length=7, max_length=24)
    from_did: str = Field(default="", max_length=24)
    branch_id: str = Field(default="", max_length=64)
    purpose: Literal[
        "missed_call_callback",
        "nurture_followup",
        "reschedule_recovery",
        "visit_reminder",
        "custom",
    ] = "custom"
    caller_name: str = Field(default="", max_length=120)
    lead_id: str = Field(default="", max_length=64)
    language: Literal["", "en-IN", "te-IN", "hi-IN"] = ""
    context_summary: str = Field(default="", max_length=500)
    time_limit: int = Field(default=600, ge=30, le=3600)
    fallback_to_messaging: bool = False
    fallback_message: str = Field(default="", max_length=600)
    respect_calling_hours: bool = True


def _forwarding_codes(e164: str) -> dict[str, str]:
    clean = (e164 or "").strip()
    if not clean:
        return {}
    return {
        "unconditional": f"**21*{clean}#",
        "no_answer": f"**61*{clean}#",
        "busy": f"**67*{clean}#",
        "cancel_all": "##002#",
    }


def _plan_did_limit(client_id: str, billing_store: BillingStorage) -> tuple[int, float, str]:
    sub = billing_store.get_or_create_subscription(client_id)
    spec = PLAN_CATALOG.get(sub.plan_code, PLAN_CATALOG["starter"])
    return (
        int(spec.get("included_dids", 1)),
        float(spec.get("did_addon_monthly_inr", 250.0)),
        sub.plan_code,
    )


@router.get("/api/v1/admin/telephony/numbers", dependencies=[Depends(require_superadmin)])
def admin_list_telephony_numbers(
    telephony_store: TelephonyStorageDep,
    status: str | None = Query(default=None),
    client_id: str | None = Query(default=None),
    provider: str | None = Query(default=None),
) -> dict[str, Any]:
    numbers = telephony_store.list_numbers(status=status, client_id=client_id, provider=provider)
    return {
        "numbers": [n.to_dict() for n in numbers],
        "counts": {
            "total": len(numbers),
            "available": sum(1 for n in numbers if n.status == "available"),
            "assigned": sum(1 for n in numbers if n.status == "assigned"),
            "quarantine": sum(1 for n in numbers if n.status == "quarantine"),
        },
    }


@router.post("/api/v1/admin/telephony/sync", dependencies=[Depends(require_superadmin)])
async def admin_sync_plivo_numbers(
    settings: SettingsDep,
    telephony_store: TelephonyStorageDep,
    bind_webhook: bool = Query(default=True),
) -> dict[str, Any]:
    try:
        result = await sync_plivo_numbers(settings, telephony_store, bind_webhook=bind_webhook)
        return {"ok": True, **result}
    except PlivoProvisioningError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Plivo sync failed: {exc}") from exc


@router.get("/api/v1/admin/telephony/available", dependencies=[Depends(require_superadmin)])
async def admin_search_available_plivo_numbers(
    settings: SettingsDep,
    country_iso: str = Query(default="IN"),
    pattern: str = Query(default=""),
    region: str = Query(default=""),
    limit: int = Query(default=20, ge=1, le=50),
) -> dict[str, Any]:
    try:
        items = await search_plivo_available_numbers(
            settings, country_iso=country_iso, pattern=pattern, region=region, limit=limit
        )
        return {"numbers": items}
    except PlivoProvisioningError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Plivo search failed: {exc}") from exc


@router.post("/api/v1/admin/telephony/numbers/buy", status_code=201, dependencies=[Depends(require_superadmin)])
async def admin_buy_plivo_number(
    payload: BuyPlivoNumberRequest,
    settings: SettingsDep,
    telephony_store: TelephonyStorageDep,
) -> dict[str, Any]:
    try:
        rec = await buy_and_bind_plivo_number(
            settings, telephony_store, number=payload.number, city=payload.city
        )
        return {"ok": True, "number": rec.to_dict()}
    except PlivoProvisioningError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Plivo number purchase failed: {exc}") from exc


@router.post("/api/v1/admin/telephony/numbers/manual", status_code=201, dependencies=[Depends(require_superadmin)])
def admin_add_manual_number(
    payload: ManualNumberRequest,
    telephony_store: TelephonyStorageDep,
) -> dict[str, Any]:
    try:
        e164 = format_e164(payload.e164_number)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    summary = telephony_store.sync_numbers(
        [
            {
                "e164_number": e164,
                "provider": payload.provider,
                "city": payload.city,
                "country": payload.country,
                "monthly_cost_inr": payload.monthly_cost_inr,
            }
        ]
    )
    rec = telephony_store.get_number(e164)
    return {"ok": True, "summary": summary, "number": rec.to_dict() if rec else None}


@router.get("/api/v1/admin/telephony/livekit-health", dependencies=[Depends(require_superadmin)])
async def admin_livekit_sip_health(settings: SettingsDep) -> dict[str, Any]:
    return await check_livekit_sip_health(settings)


@router.get("/api/v1/clients/{client_id}/telephony")
def get_client_telephony_state(
    client_id: str,
    settings: SettingsDep,
    telephony_store: TelephonyStorageDep,
    billing_store: BillingStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    require_client_access(client_id, settings, ctx)
    try:
        config = load_client_config(
            client_id, settings.client_configs_dir, database_url=settings.database_url
        )
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    assigned = telephony_store.list_numbers(status="assigned", client_id=client_id)
    available = telephony_store.list_numbers(status="available")
    included_dids, addon_price, plan_code = _plan_did_limit(client_id, billing_store)
    primary_did = (
        assigned[0].e164_number
        if assigned
        else config.integrations.telephony_did.strip()
    )
    return {
        "client_id": client_id,
        "provider": settings.telephony_provider,
        "plan_code": plan_code,
        "included_dids": included_dids,
        "did_addon_monthly_inr": addon_price,
        "primary_did": primary_did,
        "assigned_numbers": [n.to_dict() for n in assigned],
        "available_pool": [
            {"e164_number": n.e164_number, "city": n.city, "provider": n.provider}
            for n in available[:25]
        ],
        "forwarding_codes": _forwarding_codes(primary_did),
        "loop_warning": bool(
            primary_did
            and normalize_did(primary_did) == normalize_did(config.agency.failover_agent_phone)
        ),
    }


@router.post("/api/v1/clients/{client_id}/telephony/claim")
def claim_client_telephony_number(
    client_id: str,
    payload: ClaimNumberRequest,
    request: Request,
    settings: SettingsDep,
    telephony_store: TelephonyStorageDep,
    billing_store: BillingStorageDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    try:
        config = load_client_config(
            client_id, settings.client_configs_dir, database_url=settings.database_url
        )
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    is_superadmin = ctx.user is not None and ctx.user.global_role == "superadmin"
    included_dids, addon_price, _ = _plan_did_limit(client_id, billing_store)
    max_allowed = 25 if is_superadmin else max(1, included_dids)
    try:
        claimed = telephony_store.claim_number(
            client_id,
            e164_number=payload.e164_number,
            branch_id=payload.branch_id,
            city=payload.city or config.agency.city,
            max_dids=max_allowed,
            allow_quarantined=bool(payload.allow_quarantined and is_superadmin),
        )
    except DIDQuotaExceededError as exc:
        raise HTTPException(status_code=402, detail=str(exc)) from exc
    except DIDConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (NoAvailableDIDError, TelephonyPoolError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    # Keep tenant config primary DID synced when no primary DID was set or this is a tenant-level claim
    if not payload.branch_id or not config.integrations.telephony_did.strip():
        updated_cfg = config.model_copy(
            update={
                "integrations": config.integrations.model_copy(
                    update={"telephony_did": claimed.e164_number}
                )
            }
        )
        save_client_config(
            updated_cfg, settings.client_configs_dir, database_url=settings.database_url
        )

    assigned_now = telephony_store.list_numbers(status="assigned", client_id=client_id)
    if len(assigned_now) > included_dids:
        period_tag = datetime.now(UTC).strftime("%Y-%m")
        billing_store.record_usage_event(
            client_id=client_id,
            metric_type="did_addon",
            quantity=1,
            unit_rate_inr=addon_price,
            idempotency_key=f"did_addon:{client_id}:{claimed.normalized_did}:{period_tag}",
            metadata={"e164_number": claimed.e164_number, "branch_id": payload.branch_id or ""},
        )

    auth_store.log_security_event(
        event_type="telephony.did_claimed",
        client_id=client_id,
        actor_user_id=ctx.user.id if ctx.user else None,
        ip_address=get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers),
        detail={"e164_number": claimed.e164_number, "branch_id": payload.branch_id or ""},
    )
    return {
        "ok": True,
        "number": claimed.to_dict(),
        "forwarding_codes": _forwarding_codes(claimed.e164_number),
    }


@router.post("/api/v1/clients/{client_id}/telephony/release")
def release_client_telephony_number(
    client_id: str,
    payload: ReleaseNumberRequest,
    request: Request,
    settings: SettingsDep,
    telephony_store: TelephonyStorageDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    is_superadmin = ctx.user is not None and ctx.user.global_role == "superadmin"
    quarantine_hrs = 0 if (payload.force_immediate and is_superadmin) else settings.did_quarantine_hours
    try:
        released = telephony_store.release_number(
            "*" if is_superadmin else client_id,
            payload.e164_number,
            quarantine_hours=quarantine_hrs,
        )
    except DIDConflictError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except (NoAvailableDIDError, TelephonyPoolError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    try:
        config = load_client_config(
            client_id, settings.client_configs_dir, database_url=settings.database_url
        )
        if normalize_did(config.integrations.telephony_did) == released.normalized_did:
            remaining = telephony_store.list_numbers(status="assigned", client_id=client_id)
            next_did = remaining[0].e164_number if remaining else ""
            updated_cfg = config.model_copy(
                update={
                    "integrations": config.integrations.model_copy(
                        update={"telephony_did": next_did}
                    )
                }
            )
            save_client_config(
                updated_cfg, settings.client_configs_dir, database_url=settings.database_url
            )
    except ClientConfigNotFoundError:
        pass

    auth_store.log_security_event(
        event_type="telephony.did_released",
        client_id=client_id,
        actor_user_id=ctx.user.id if ctx.user else None,
        ip_address=get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers),
        detail={"e164_number": released.e164_number, "quarantine_hours": quarantine_hrs},
    )
    return {"ok": True, "number": released.to_dict()}


@router.post("/api/v1/clients/{client_id}/telephony/test-call")
async def test_client_telephony_route(
    client_id: str,
    payload: TestCallRequest,
    settings: SettingsDep,
    telephony_store: TelephonyStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    allowed, retry_after = shared_rate_limiter.check(
        f"test_call:{client_id}",
        limit=5,
        window_seconds=3600,
        database_url=settings.database_url,
    )
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Test call limit reached (5/hour). Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )
    try:
        config = load_client_config(
            client_id, settings.client_configs_dir, database_url=settings.database_url
        )
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    assigned = telephony_store.list_numbers(status="assigned", client_id=client_id)
    active_did = payload.from_did.strip() or (
        assigned[0].e164_number if assigned else config.integrations.telephony_did.strip()
    )
    if not active_did:
        raise HTTPException(status_code=422, detail="Claim or assign a DID before running a test call.")

    route = telephony_store.resolve_did_route(active_did)
    sip_ready = bool(settings.livekit_sip_trunk_uri.strip())
    result: dict[str, Any] = {
        "ok": sip_ready and (route is not None or bool(config.integrations.telephony_did.strip())),
        "from_did": active_did,
        "resolved_client_id": route.client_id if route else client_id,
        "sip_trunk_configured": sip_ready,
        "live_call_initiated": False,
    }
    if payload.place_live_call:
        target = payload.to_phone.strip() or config.agency.failover_agent_phone.strip()
        if not target:
            raise HTTPException(status_code=422, detail="Target phone number is required for live call test.")
        if normalize_did(target) == normalize_did(active_did):
            raise HTTPException(status_code=422, detail="Target phone cannot match the AI DID itself.")
        outbound_rec = telephony_store.create_outbound_call(
            client_id=client_id,
            from_did=active_did,
            to_phone=target,
            branch_id=route.branch_id if route and route.branch_id else "",
            purpose="test_call",
            prompt_context={"summary": "Live AI receptionist outbound verification test call."},
        )
        try:
            call_res = await trigger_plivo_test_call(
                settings,
                to_phone=target,
                from_did=active_did,
                outbound_id=outbound_rec.id,
            )
            telephony_store.update_outbound_call(
                outbound_rec.id,
                client_id=client_id,
                plivo_request_uuid=str(call_res.get("request_uuid") or ""),
            )
            result["live_call_initiated"] = True
            result["outbound_id"] = outbound_rec.id
            result["call"] = call_res
        except PlivoProvisioningError as exc:
            telephony_store.update_outbound_call(
                outbound_rec.id, client_id=client_id, status="failed", error_detail=str(exc)
            )
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception as exc:
            telephony_store.update_outbound_call(
                outbound_rec.id, client_id=client_id, status="failed", error_detail=str(exc)
            )
            raise HTTPException(status_code=502, detail=f"Test call failed: {exc}") from exc
    return result


@router.get("/api/v1/clients/{client_id}/telephony/outbound-calls")
def list_client_outbound_calls(
    client_id: str,
    settings: SettingsDep,
    telephony_store: TelephonyStorageDep,
    ctx: SessionCtxDep,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    require_client_access(client_id, settings, ctx)
    calls = telephony_store.list_outbound_calls(client_id, limit=limit)
    return {"outbound_calls": [c.to_dict() for c in calls]}


@router.post("/api/v1/clients/{client_id}/telephony/outbound-call", status_code=201)
async def create_client_outbound_call(
    client_id: str,
    payload: OutboundCallRequest,
    request: Request,
    settings: SettingsDep,
    telephony_store: TelephonyStorageDep,
    billing_store: BillingStorageDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    allowed, retry_after = shared_rate_limiter.check(
        f"outbound_call:{client_id}",
        limit=30,
        window_seconds=3600,
        database_url=settings.database_url,
    )
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Outbound call rate limit reached (30/hour). Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    try:
        config = load_client_config(
            client_id, settings.client_configs_dir, database_url=settings.database_url
        )
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if _should_route_to_failover(client_id, billing_store):
        raise HTTPException(
            status_code=402,
            detail="Subscription is paused or voice quota is capped; outbound calls are disabled.",
        )
    if not settings.livekit_sip_trunk_uri.strip():
        raise HTTPException(status_code=503, detail="LIVEKIT_SIP_TRUNK_URI is not configured.")

    if payload.respect_calling_hours and not is_within_calling_hours(
        config.agency.timezone,
        settings.outbound_call_start_hour,
        settings.outbound_call_end_hour,
    ):
        raise HTTPException(
            status_code=422,
            detail=(
                f"Outbound calls are permitted only between "
                f"{settings.outbound_call_start_hour:02d}:00 and {settings.outbound_call_end_hour:02d}:00 "
                f"({config.agency.timezone})."
            ),
        )

    try:
        from_did, resolved_branch = telephony_store.resolve_tenant_outbound_did(
            client_id,
            preferred_did=payload.from_did,
            config_did=config.integrations.telephony_did,
            branch_id=payload.branch_id,
        )
        target_e164 = format_e164(payload.to_phone)
    except DIDConflictError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except (NoAvailableDIDError, TelephonyPoolError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if settings.call_connections_enabled:
        profile=cc.lookup(settings,client_id,target_e164)
        if profile.get("do_not_contact") or profile.get("closed"):
            raise HTTPException(409,"CRM contact is suppressed or closed.")
    if normalize_did(target_e164) == normalize_did(from_did):
        raise HTTPException(status_code=422, detail="Target phone cannot match the outbound DID itself.")

    prompt_ctx: dict[str, Any] = {}
    if payload.context_summary.strip():
        prompt_ctx["summary"] = payload.context_summary.strip()

    outbound_rec = telephony_store.create_outbound_call(
        client_id=client_id,
        from_did=from_did,
        to_phone=target_e164,
        branch_id=resolved_branch,
        purpose=payload.purpose,
        caller_name=payload.caller_name,
        lead_id=payload.lead_id,
        language=payload.language,
        prompt_context=prompt_ctx,
        fallback_to_messaging=payload.fallback_to_messaging,
        fallback_message=payload.fallback_message,
    )

    try:
        call_res = await place_plivo_outbound_call(
            settings,
            outbound_id=outbound_rec.id,
            to_phone=target_e164,
            from_did=from_did,
            time_limit=payload.time_limit,
        )
        updated = telephony_store.update_outbound_call(
            outbound_rec.id,
            client_id=client_id,
            plivo_request_uuid=str(call_res.get("request_uuid") or ""),
        )
    except PlivoProvisioningError as exc:
        telephony_store.update_outbound_call(
            outbound_rec.id, client_id=client_id, status="failed", error_detail=str(exc)
        )
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        telephony_store.update_outbound_call(
            outbound_rec.id, client_id=client_id, status="failed", error_detail=str(exc)
        )
        raise HTTPException(status_code=502, detail=f"Outbound call failed: {exc}") from exc

    auth_store.log_security_event(
        event_type="telephony.outbound_call_initiated",
        client_id=client_id,
        actor_user_id=ctx.user.id if ctx.user else None,
        ip_address=get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers),
        detail={
            "outbound_id": outbound_rec.id,
            "from_did": from_did,
            "to_phone": target_e164,
            "purpose": payload.purpose,
        },
    )
    return {
        "ok": True,
        "outbound_call": (updated or outbound_rec).to_dict(),
        "call": call_res,
    }
