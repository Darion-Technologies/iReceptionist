"""Admin overview, tenant client CRUD, CRM calls/leads/DPDP, and WebRTC demo token routes."""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict
from datetime import timedelta
from pathlib import Path
from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from livekit import api as livekit_api
from pydantic import BaseModel, Field

from ireceptionist.api.auth_routes import (
    SessionCtxDep,
    _require_client_admin,
    require_client_access,
    require_superadmin,
    require_tenant_or_superadmin,
)
from ireceptionist.api.deps import (
    SettingsDep,
    StorageDep,
    WhatsAppStorageDep,
    validate_client_config_security,
)
from ireceptionist.api.rate_limit import SlidingWindowRateLimiter, get_client_ip
from ireceptionist.api.routes.booking_routes import enrich_bookings
from ireceptionist.config import (
    ClientConfig,
    ClientConfigNotFoundError,
    DuplicateDIDError,
    delete_client_config,
    list_client_configs,
    load_client_config,
    save_client_config,
    validate_unique_did,
)
from ireceptionist.integrations import call_connections as cc
from ireceptionist.integrations.brochure_storage import BrochureStorage
from ireceptionist.integrations.storage import LeadRecord, QualificationStatus
from ireceptionist.integrations.whatsapp_brochure import enabled as brochure_enabled
from ireceptionist.settings import AppSettings, get_settings

router = APIRouter()
_FALLBACK_DEMO_LIMITER = SlidingWindowRateLimiter()


class ActiveClientRequest(BaseModel):
    client_id: str


class LeadPatch(BaseModel):
    qualification_status: QualificationStatus | None = None
    qualification_notes: str | None = None
    caller_name: str | None = Field(default=None, max_length=120)
    caller_phone: str | None = Field(default=None, max_length=32)
    budget_min_inr: int | None = Field(default=None, ge=0)
    budget_max_inr: int | None = Field(default=None, ge=0)
    preferred_locations: list[str] | None = None
    asset_category: str | None = Field(default=None, max_length=80)
    acquisition_timeline: str | None = Field(default=None, max_length=80)


class DemoTokenRequest(BaseModel):
    client_id: str = Field(default="darion_demo_realty", min_length=1, max_length=64)
    language: Literal["en-IN", "te-IN", "hi-IN"] = "en-IN"
    participant_name: str = Field(default="Browser Prospect", min_length=1, max_length=64)


class DpdpEraseRequest(BaseModel):
    phone: str = Field(min_length=6, max_length=32)


def _persist_active_client_env(client_id: str) -> None:
    os.environ["ACTIVE_CLIENT_ID"] = client_id
    env_path = Path(".env")
    if env_path.is_file():
        lines = env_path.read_text(encoding="utf-8").splitlines()
        replaced = False
        out: list[str] = []
        for line in lines:
            if line.startswith("ACTIVE_CLIENT_ID="):
                out.append(f"ACTIVE_CLIENT_ID={client_id}")
                replaced = True
            else:
                out.append(line)
        if not replaced:
            out.append(f"ACTIVE_CLIENT_ID={client_id}")
        env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    get_settings.cache_clear()


@router.get("/api/v1/admin/overview", dependencies=[Depends(require_superadmin)])
def admin_overview(
    settings: SettingsDep,
    storage: StorageDep,
) -> dict[str, Any]:
    clients = list_client_configs(
        settings.client_configs_dir, database_url=settings.database_url
    )
    counts = storage.get_overview_counts()
    active_cfg = next(
        (c for c in clients if c.client_id == settings.active_client_id), None
    )
    return {
        "environment": settings.app_env,
        "active_client_id": settings.active_client_id,
        "storage_backend": storage.backend_name,
        "telephony": {
            "provider": settings.telephony_provider,
            "did_number": settings.plivo_did_number or settings.exotel_did_number,
            "livekit_url": settings.livekit_url,
            "sip_trunk_uri": settings.livekit_sip_trunk_uri,
        },
        "active_pipeline": (
            active_cfg.voice_pipeline.model_dump() if active_cfg else {}
        ),
        "counts": {
            "clients": len(clients),
            **counts,
        },
        "clients": [
            {
                "client_id": c.client_id,
                "name": c.agency.name,
                "city": c.agency.city,
                "vertical": c.vertical,
                "projects_count": len(c.inventory),
                "voice_pipeline": c.voice_pipeline.model_dump(),
                "is_active": c.client_id == settings.active_client_id,
            }
            for c in clients
        ],
    }


@router.post("/api/v1/admin/active-client", dependencies=[Depends(require_superadmin)])
def set_active_client(
    payload: ActiveClientRequest,
    settings: SettingsDep,
) -> dict[str, str]:
    try:
        load_client_config(
            payload.client_id, settings.client_configs_dir, database_url=settings.database_url
        )
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    _persist_active_client_env(payload.client_id)
    return {"active_client_id": payload.client_id}


@router.get("/api/v1/clients", dependencies=[Depends(require_superadmin)])
def list_clients(settings: SettingsDep) -> list[dict[str, Any]]:
    return [
        c.model_dump()
        for c in list_client_configs(
            settings.client_configs_dir, database_url=settings.database_url
        )
    ]


@router.post("/api/v1/clients", status_code=201, dependencies=[Depends(require_superadmin)])
def create_client(
    payload: dict[str, Any],
    settings: SettingsDep,
) -> dict[str, Any]:
    cfg = ClientConfig.model_validate(payload)
    if not re.fullmatch(r"[a-z0-9_-]{2,64}", cfg.client_id):
        raise HTTPException(
            status_code=422,
            detail="client_id must match [a-z0-9_-]{2,64}",
        )
    try:
        load_client_config(
            cfg.client_id, settings.client_configs_dir, database_url=settings.database_url
        )
        raise HTTPException(
            status_code=409, detail=f"Client {cfg.client_id!r} already exists."
        )
    except ClientConfigNotFoundError:
        pass
    try:
        validate_unique_did(
            cfg, settings.client_configs_dir, database_url=settings.database_url
        )
        save_client_config(
            cfg, settings.client_configs_dir, database_url=settings.database_url
        )
    except DuplicateDIDError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return cfg.model_dump()


@router.get("/api/v1/clients/{client_id}/config", dependencies=[Depends(require_client_access)])
def get_client_profile(
    client_id: str,
    settings: SettingsDep,
) -> dict[str, Any]:
    try:
        config = load_client_config(
            client_id, settings.client_configs_dir, database_url=settings.database_url
        )
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return config.model_dump()


@router.put("/api/v1/clients/{client_id}/config")
def update_client_profile(
    client_id: str,
    payload: dict[str, Any],
    settings: SettingsDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    if payload.get("client_id", client_id) != client_id:
        raise HTTPException(409, "Configuration belongs to a different tenant.")
    cfg = ClientConfig.model_validate({**payload, "client_id": client_id})
    validate_client_config_security(client_id, cfg, settings)
    try:
        validate_unique_did(
            cfg, settings.client_configs_dir, database_url=settings.database_url
        )
        save_client_config(
            cfg, settings.client_configs_dir, database_url=settings.database_url
        )
    except DuplicateDIDError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return cfg.model_dump()


@router.delete("/api/v1/clients/{client_id}", dependencies=[Depends(require_superadmin)])
def delete_client(
    client_id: str,
    settings: SettingsDep,
) -> dict[str, Any]:
    deleted = delete_client_config(
        client_id, settings.client_configs_dir, database_url=settings.database_url
    )
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Client {client_id!r} not found.")
    return {"deleted": True, "client_id": client_id}


@router.get("/api/v1/clients/{client_id}/dashboard", dependencies=[Depends(require_client_access)])
def client_dashboard(
    client_id: str,
    settings: SettingsDep,
    storage: StorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    try:
        config = load_client_config(
            client_id, settings.client_configs_dir, database_url=settings.database_url
        )
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    call_records, lead_records, booking_records = storage.list_dashboard_records(
        client_id=client_id
    )
    bookings = enrich_bookings(
        storage,
        client_id=client_id,
        calls=call_records,
        leads=lead_records,
        bookings=booking_records,
    )
    leads = _leads_with_brochure_status(settings, client_id, lead_records)
    calls = [asdict(call) for call in call_records]
    allowed_ids: set[str] | None = None
    if settings.auth_mode.lower() == "enforced":
        if ctx.user is None:
            allowed_ids = set()
        elif ctx.user.global_role != "superadmin":
            allowed_ids = {m.client_id for m in ctx.memberships}
    all_clients = [
        {"client_id": c.client_id, "name": c.agency.name, "city": c.agency.city}
        for c in list_client_configs(
            settings.client_configs_dir, database_url=settings.database_url
        )
        if allowed_ids is None or c.client_id in allowed_ids
    ]
    return {
        "client": config.model_dump(),
        "all_clients": all_clients,
        "bookings": bookings,
        "leads": leads,
        "calls": calls,
        "stats": {
            "total_bookings": len(bookings),
            "confirmed_bookings": sum(
                1 for b in bookings if b["confirmation_status"] == "confirmed"
            ),
            "completed_bookings": sum(
                1 for b in bookings if b["confirmation_status"] == "completed"
            ),
            "total_leads": len(leads),
            "qualified_leads": sum(
                1 for lead in leads if lead["qualification_status"] == "qualified"
            ),
            "total_calls": len(calls),
        },
    }


@router.get("/api/v1/calls")
def list_calls(
    settings: SettingsDep,
    storage: StorageDep,
    ctx: SessionCtxDep,
    client_id: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=100),
) -> list[dict[str, Any]]:
    require_tenant_or_superadmin(client_id, settings, ctx)
    return [
        asdict(call)
        for call in storage.list_call_sessions(client_id=client_id, offset=offset, limit=limit)
    ]


@router.get("/api/v1/calls/{call_session_id}")
def get_call(
    call_session_id: UUID,
    client_id: str,
    settings: SettingsDep,
    storage: StorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    require_client_access(client_id, settings, ctx)
    session = storage.get_call_session(str(call_session_id))
    if session is None or session.client_id != client_id:
        raise HTTPException(404, "Call session not found.")
    return asdict(session)


@router.get("/api/v1/leads")
def list_leads(
    settings: SettingsDep,
    storage: StorageDep,
    ctx: SessionCtxDep,
    client_id: str | None = Query(default=None),
) -> list[dict[str, Any]]:
    require_tenant_or_superadmin(client_id, settings, ctx)
    return _leads_with_brochure_status(settings, client_id, storage.list_leads(client_id=client_id))


def _leads_with_brochure_status(
    settings: AppSettings, client_id: str | None, lead_records: list[LeadRecord]
) -> list[dict[str, Any]]:
    statuses = (
        BrochureStorage(settings.database_url).lead_statuses(client_id, [lead.id for lead in lead_records])
        if brochure_enabled(settings)
        else {}
    )
    return [
        asdict(lead) | ({"whatsapp_brochure_status": statuses[lead.id]} if lead.id in statuses else {})
        for lead in lead_records
    ]


@router.patch("/api/v1/leads/{lead_id}")
def patch_lead(
    lead_id: str,
    payload: LeadPatch,
    settings: SettingsDep,
    storage: StorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    existing_lead = storage.get_lead(lead_id)
    if existing_lead is None:
        raise HTTPException(status_code=404, detail="Lead not found.")
    require_client_access(existing_lead.client_id, settings, ctx)
    updated = storage.update_lead_details(
        lead_id,
        caller_name=payload.caller_name,
        caller_phone=payload.caller_phone,
        budget_min_inr=payload.budget_min_inr,
        budget_max_inr=payload.budget_max_inr,
        preferred_locations=payload.preferred_locations,
        asset_category=payload.asset_category,
        acquisition_timeline=payload.acquisition_timeline,
        qualification_status=payload.qualification_status,
        qualification_notes=payload.qualification_notes,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Lead not found.")
    return asdict(updated)


@router.delete("/api/v1/leads/{lead_id}")
def delete_lead(
    lead_id: str,
    settings: SettingsDep,
    storage: StorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    existing_lead = storage.get_lead(lead_id)
    if existing_lead is None:
        raise HTTPException(status_code=404, detail="Lead not found.")
    _require_client_admin(existing_lead.client_id, settings, ctx)
    storage.delete_lead(lead_id)
    return {"deleted": True, "lead_id": lead_id}


@router.delete("/api/v1/calls/{call_session_id}")
def delete_call(
    call_session_id: str,
    settings: SettingsDep,
    storage: StorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    existing_call = storage.get_call_session(call_session_id)
    if existing_call is None:
        raise HTTPException(status_code=404, detail="Call session not found.")
    _require_client_admin(existing_call.client_id, settings, ctx)
    storage.delete_call_session(call_session_id)
    return {"deleted": True, "call_session_id": call_session_id}


@router.get("/api/v1/calls/{call_session_id}/transcript")
def get_call_transcript(
    call_session_id: str,
    settings: SettingsDep,
    storage: StorageDep,
    ctx: SessionCtxDep,
) -> list[dict[str, Any]]:
    session = storage.get_call_session(call_session_id)
    if session is None:
        if settings.auth_mode.lower() == "enforced" and ctx.user is None:
            raise HTTPException(status_code=401, detail="Authentication required.")
        raise HTTPException(status_code=404, detail="Call session not found.")
    require_client_access(session.client_id, settings, ctx)
    return [asdict(entry) for entry in storage.get_transcript(call_session_id)]


@router.get("/api/v1/clients/{client_id}/dpdp/export")
def export_dpdp_caller_data(
    client_id: str,
    settings: SettingsDep,
    storage: StorageDep,
    ctx: SessionCtxDep,
    phone: str = Query(min_length=6, max_length=32),
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    return storage.export_caller_data(client_id, phone)


@router.post("/api/v1/clients/{client_id}/dpdp/erase")
def erase_dpdp_caller_data(
    client_id: str,
    payload: DpdpEraseRequest,
    settings: SettingsDep,
    storage: StorageDep,
    whatsapp_store: WhatsAppStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    if settings.call_connections_enabled:
        try:
            digest=cc.phone_hash(settings,client_id,payload.phone)
        except ValueError:
            digest=None
        if digest:
            cc.query(settings,client_id,"DELETE FROM crm_context WHERE client_id=%s AND phone_hash=%s",(client_id,digest))
    counts = storage.erase_caller_pii(client_id, payload.phone)
    messaging_erased = whatsapp_store.erase_phone_records(client_id, payload.phone)
    return {"erased": True, "client_id": client_id, "messaging_erased": messaging_erased, **counts}


@router.post("/api/v1/demo/token")
def create_demo_token(
    request: Request,
    payload: DemoTokenRequest,
    settings: SettingsDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    demo_limiter = getattr(request.app.state, "demo_rate_limiter", _FALLBACK_DEMO_LIMITER)
    allowed, retry_after = demo_limiter.check(
        f"demo:{get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers)}",
        limit=settings.demo_token_rate_limit_per_min,
        window_seconds=60,
        database_url=settings.database_url,
    )
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Too many voice demo token requests. Please retry in a minute.",
            headers={"Retry-After": str(retry_after)},
        )
    if (
        settings.auth_mode.lower() == "enforced"
        and payload.client_id != settings.active_client_id
    ):
        if ctx.user is None:
            raise HTTPException(
                status_code=403,
                detail="Public voice demo is restricted to the active showcase workspace.",
            )
        require_client_access(payload.client_id, settings, ctx)
    try:
        config = load_client_config(
            payload.client_id,
            settings.client_configs_dir,
            database_url=settings.database_url,
        )
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if (
        not settings.livekit_url
        or not settings.livekit_api_key
        or not settings.livekit_api_secret
    ):
        raise HTTPException(
            status_code=503,
            detail="LiveKit WebRTC credentials are not configured.",
        )

    room_name = f"demo-{config.client_id}-{uuid4().hex[:8]}"
    identity = f"web-{uuid4().hex[:6]}"
    dispatch_meta = json.dumps(
        {
            "client_id": config.client_id,
            "language": payload.language,
            "source": "web_demo",
        }
    )
    token = (
        livekit_api.AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(identity)
        .with_name(payload.participant_name)
        .with_ttl(timedelta(minutes=15))
        .with_grants(
            livekit_api.VideoGrants(
                room_join=True,
                room=room_name,
                can_publish=True,
                can_subscribe=True,
                can_publish_data=True,
            )
        )
        .with_room_config(
            livekit_api.RoomConfiguration(
                agents=[
                    livekit_api.RoomAgentDispatch(
                        agent_name=settings.livekit_agent_name.strip(), metadata=dispatch_meta
                    )
                ]
            )
        )
        .to_jwt()
    )
    return {
        "token": token,
        "livekit_url": settings.livekit_url,
        "room_name": room_name,
        "identity": identity,
        "client_id": config.client_id,
        "agency_name": config.agency.name,
    }
