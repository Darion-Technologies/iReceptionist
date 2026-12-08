"""In-portal customer support ticketing and transcript escalation API routes."""

from __future__ import annotations

from dataclasses import asdict
from functools import lru_cache
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ireceptionist.api.auth_routes import (
    SessionCtxDep,
    SettingsDep,
    require_client_access,
    require_superadmin,
)
from ireceptionist.api.billing_routes import BillingStorageDep
from ireceptionist.config import ClientConfigNotFoundError, load_client_config
from ireceptionist.integrations.support_storage import (
    SLA_BY_PLAN,
    SupportStorage,
    SupportTicketRecord,
    TicketCategory,
    TicketPriority,
    TicketStatus,
)
from ireceptionist.settings import (
    AppSettings,
    get_settings,
    resolve_runtime_storage_args,
)


@lru_cache(maxsize=4)
def _cached_support_storage(database_url: str, sqlite_path: str) -> SupportStorage:
    return SupportStorage(database_url=database_url, sqlite_path=sqlite_path)


def get_support_storage(settings: Annotated[AppSettings, Depends(get_settings)]) -> SupportStorage:
    db_url, sqlite_path = resolve_runtime_storage_args(settings)
    return _cached_support_storage(db_url, sqlite_path)


get_support_storage.cache_clear = _cached_support_storage.cache_clear  # type: ignore[attr-defined]
SupportStorageDep = Annotated[SupportStorage, Depends(get_support_storage)]


def _serialize_ticket(t: SupportTicketRecord) -> dict[str, Any]:
    d = asdict(t)
    d["created_at"] = t.created_at.isoformat()
    d["resolved_at"] = t.resolved_at.isoformat() if t.resolved_at else None
    return d


class CreateTicketRequest(BaseModel):
    category: TicketCategory = "voice_tuning"
    priority: TicketPriority | None = None
    subject: str = Field(min_length=3, max_length=160)
    description: str = Field(min_length=5, max_length=2500)
    call_session_id: str | None = None


class UpdateTicketStatusRequest(BaseModel):
    status: TicketStatus


router = APIRouter()


@router.get("/api/v1/clients/{client_id}/support")
def get_client_support(
    client_id: str,
    settings: SettingsDep,
    support: SupportStorageDep,
    billing: BillingStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    require_client_access(client_id, settings, ctx)
    try:
        load_client_config(client_id, settings.client_configs_dir, database_url=settings.database_url)
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    sub = billing.get_or_create_subscription(client_id)
    sla = SLA_BY_PLAN.get(sub.plan_code, SLA_BY_PLAN["starter"])
    tickets = support.list_tickets(client_id=client_id)
    return {
        "client_id": client_id,
        "plan_code": sub.plan_code,
        "sla": sla,
        "tickets": [_serialize_ticket(t) for t in tickets],
    }


@router.post("/api/v1/clients/{client_id}/support/tickets", status_code=201)
def create_client_support_ticket(
    client_id: str,
    payload: CreateTicketRequest,
    settings: SettingsDep,
    support: SupportStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    require_client_access(client_id, settings, ctx)
    try:
        load_client_config(client_id, settings.client_configs_dir, database_url=settings.database_url)
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    priority: TicketPriority = payload.priority or (
        "p1" if payload.category == "outage" else "p2"
    )
    ticket = support.create_ticket(
        client_id=client_id,
        created_by_user_id=ctx.user.id if ctx.user else None,
        call_session_id=payload.call_session_id,
        category=payload.category,
        priority=priority,
        subject=payload.subject,
        description=payload.description,
    )
    return _serialize_ticket(ticket)


@router.get("/api/v1/admin/support/tickets", dependencies=[Depends(require_superadmin)])
def admin_list_support_tickets(support: SupportStorageDep) -> dict[str, Any]:
    tickets = support.list_tickets(limit=100)
    return {
        "counts": {
            "total": len(tickets),
            "open": sum(1 for t in tickets if t.status == "open"),
            "in_progress": sum(1 for t in tickets if t.status == "in_progress"),
            "p1_open": sum(1 for t in tickets if t.priority == "p1" and t.status != "resolved"),
        },
        "tickets": [_serialize_ticket(t) for t in tickets],
    }


@router.patch(
    "/api/v1/admin/support/tickets/{ticket_id}",
    dependencies=[Depends(require_superadmin)],
)
def admin_update_support_ticket(
    ticket_id: str,
    payload: UpdateTicketStatusRequest,
    support: SupportStorageDep,
) -> dict[str, Any]:
    updated = support.update_ticket_status(ticket_id, payload.status)
    if updated is None:
        raise HTTPException(status_code=404, detail="Support ticket not found.")
    return _serialize_ticket(updated)
