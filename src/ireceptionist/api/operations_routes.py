"""FastAPI routes for Phases 14-16: Opportunity Recovery, Workflows, and Outcome Verification."""

from __future__ import annotations

from dataclasses import asdict
from functools import lru_cache
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from ireceptionist.api.auth_routes import (
    AuthStorageDep,
    SessionCtxDep,
    SettingsDep,
    _require_client_admin,
    require_client_access,
    require_superadmin,
)
from ireceptionist.api.deps import StorageDep
from ireceptionist.api.rate_limit import get_client_ip
from ireceptionist.api.support_routes import SupportStorageDep
from ireceptionist.config import (
    ClientConfigNotFoundError,
    list_client_configs,
    load_client_config,
)
from ireceptionist.operations import (
    OperationsStorage,
    OpportunityRecord,
    OutcomeEvidenceRecord,
    PolicyViolationError,
    StructuredActionProposal,
    WorkflowRunRecord,
    approve_workflow_run,
    cancel_workflow_run,
    execute_due_workflows,
    pause_workflow_run,
    record_verified_outcome,
    resume_workflow_run,
    scan_tenant_opportunities,
    submit_action_proposal,
)
from ireceptionist.operations.policies import (
    EvidenceConfidence,
    EvidenceSource,
    OutcomeStage,
)
from ireceptionist.settings import AppSettings, get_settings

router = APIRouter()


@lru_cache(maxsize=4)
def _cached_operations_storage(database_url: str, sqlite_path: str) -> OperationsStorage:
    return OperationsStorage(database_url=database_url, sqlite_path=sqlite_path)


def get_operations_storage(
    settings: Annotated[AppSettings, Depends(get_settings)],
) -> OperationsStorage:
    sqlite_path = "" if settings.app_env == "test" else str(settings.sqlite_db_path)
    return _cached_operations_storage(settings.database_url, sqlite_path)


get_operations_storage.cache_clear = _cached_operations_storage.cache_clear  # type: ignore[attr-defined]
OperationsStorageDep = Annotated[OperationsStorage, Depends(get_operations_storage)]


def _ser_opp(opp: OpportunityRecord) -> dict[str, Any]:
    d = asdict(opp)
    d["recovery_deadline"] = opp.recovery_deadline.isoformat() if opp.recovery_deadline else None
    d["created_at"] = opp.created_at.isoformat()
    d["updated_at"] = opp.updated_at.isoformat()
    return d


def _ser_wf(wf: WorkflowRunRecord) -> dict[str, Any]:
    d = asdict(wf)
    d["approved_at"] = wf.approved_at.isoformat() if wf.approved_at else None
    d["scheduled_for"] = wf.scheduled_for.isoformat()
    d["created_at"] = wf.created_at.isoformat()
    d["updated_at"] = wf.updated_at.isoformat()
    return d


def _ser_outcome(out: OutcomeEvidenceRecord) -> dict[str, Any]:
    d = asdict(out)
    d["recorded_at"] = out.recorded_at.isoformat()
    return d


class RecordOutcomeRequest(BaseModel):
    opportunity_id: str | None = None
    workflow_run_id: str | None = None
    stage: OutcomeStage
    evidence_source: EvidenceSource
    confidence: EvidenceConfidence = "medium"
    attribution_key: str = Field(min_length=4, max_length=160)
    verified_value_inr: float = Field(default=0.0, ge=0.0)
    provenance: dict[str, Any] = Field(default_factory=dict)


class DisputeOutcomeRequest(BaseModel):
    dispute_status: Literal["disputed", "corrected", "upheld"] = "disputed"
    reason: str = Field(min_length=3, max_length=400)
    corrected_value_inr: float | None = Field(default=None, ge=0.0)


@router.post("/api/v1/clients/{client_id}/opportunities/scan")
def scan_client_opportunities(
    client_id: str,
    settings: SettingsDep,
    storage: StorageDep,
    support: SupportStorageDep,
    ops: OperationsStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    try:
        cfg = load_client_config(
            client_id, settings.client_configs_dir, database_url=settings.database_url
        )
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return scan_tenant_opportunities(
        config=cfg,
        call_storage=storage,
        support_storage=support,
        ops_storage=ops,
    )


@router.get("/api/v1/clients/{client_id}/opportunities")
def list_client_opportunities(
    client_id: str,
    settings: SettingsDep,
    ops: OperationsStorageDep,
    ctx: SessionCtxDep,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict[str, Any]]:
    require_client_access(client_id, settings, ctx)
    return [_ser_opp(o) for o in ops.list_opportunities(client_id, limit=limit)]


@router.post("/api/v1/clients/{client_id}/opportunities/propose-action", status_code=201)
def propose_opportunity_action(
    client_id: str,
    payload: StructuredActionProposal,
    settings: SettingsDep,
    ops: OperationsStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    try:
        load_client_config(client_id, settings.client_configs_dir, database_url=settings.database_url)
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    try:
        wf, created = submit_action_proposal(
            client_id=client_id,
            proposal=payload,
            ops_storage=ops,
        )
    except PolicyViolationError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return {"created": created, "workflow": _ser_wf(wf)}


@router.get("/api/v1/clients/{client_id}/workflows")
def list_client_workflows(
    client_id: str,
    settings: SettingsDep,
    ops: OperationsStorageDep,
    ctx: SessionCtxDep,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict[str, Any]]:
    require_client_access(client_id, settings, ctx)
    return [_ser_wf(w) for w in ops.list_workflow_runs(client_id, limit=limit)]


@router.post("/api/v1/clients/{client_id}/workflows/{workflow_id}/approve")
def approve_client_workflow(
    client_id: str,
    workflow_id: str,
    request: Request,
    settings: SettingsDep,
    ops: OperationsStorageDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    try:
        updated = approve_workflow_run(
            client_id=client_id,
            workflow_id=workflow_id,
            approver_user_id=ctx.user.id if ctx.user else None,
            ops_storage=ops,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="Workflow run not found.")
    auth_store.log_security_event(
        event_type="workflow.approved",
        client_id=client_id,
        actor_user_id=ctx.user.id if ctx.user else None,
        ip_address=get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers),
        detail={"workflow_id": workflow_id, "workflow_type": updated.workflow_type},
    )
    return _ser_wf(updated)


@router.post("/api/v1/clients/{client_id}/workflows/{workflow_id}/pause")
def pause_client_workflow(
    client_id: str,
    workflow_id: str,
    settings: SettingsDep,
    ops: OperationsStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    try:
        updated = pause_workflow_run(client_id, workflow_id, ops)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="Workflow run not found.")
    return _ser_wf(updated)


@router.post("/api/v1/clients/{client_id}/workflows/{workflow_id}/resume")
def resume_client_workflow(
    client_id: str,
    workflow_id: str,
    settings: SettingsDep,
    ops: OperationsStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    try:
        updated = resume_workflow_run(client_id, workflow_id, ops)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="Workflow run not found.")
    return _ser_wf(updated)


@router.post("/api/v1/clients/{client_id}/workflows/{workflow_id}/cancel")
def cancel_client_workflow(
    client_id: str,
    workflow_id: str,
    request: Request,
    settings: SettingsDep,
    ops: OperationsStorageDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    try:
        updated = cancel_workflow_run(client_id, workflow_id, ops)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="Workflow run not found.")
    auth_store.log_security_event(
        event_type="workflow.cancelled",
        client_id=client_id,
        actor_user_id=ctx.user.id if ctx.user else None,
        ip_address=get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers),
        detail={"workflow_id": workflow_id},
    )
    return _ser_wf(updated)


@router.post("/api/v1/clients/{client_id}/workflows/run-due")
async def run_client_due_workflows(
    client_id: str,
    settings: SettingsDep,
    ops: OperationsStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    try:
        cfg = load_client_config(
            client_id, settings.client_configs_dir, database_url=settings.database_url
        )
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return await execute_due_workflows(
        ops_storage=ops,
        settings=settings,
        client_id=client_id,
        config_by_client={client_id: cfg},
    )


@router.post("/api/v1/clients/{client_id}/outcomes/record", status_code=201)
def record_client_outcome(
    client_id: str,
    payload: RecordOutcomeRequest,
    settings: SettingsDep,
    ops: OperationsStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    try:
        rec, created = record_verified_outcome(
            client_id=client_id,
            opportunity_id=payload.opportunity_id,
            workflow_run_id=payload.workflow_run_id,
            stage=payload.stage,
            evidence_source=payload.evidence_source,
            confidence=payload.confidence,
            attribution_key=payload.attribution_key,
            verified_value_inr=payload.verified_value_inr,
            provenance=payload.provenance,
            ops_storage=ops,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"created": created, "outcome": _ser_outcome(rec)}


@router.post("/api/v1/clients/{client_id}/outcomes/{evidence_id}/dispute")
def dispute_client_outcome(
    client_id: str,
    evidence_id: str,
    payload: DisputeOutcomeRequest,
    request: Request,
    settings: SettingsDep,
    ops: OperationsStorageDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    updated = ops.dispute_outcome(
        client_id=client_id,
        evidence_id=evidence_id,
        dispute_status=payload.dispute_status,
        reason=payload.reason,
        corrected_value_inr=payload.corrected_value_inr,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Outcome evidence not found.")
    auth_store.log_security_event(
        event_type="outcome.disputed",
        client_id=client_id,
        actor_user_id=ctx.user.id if ctx.user else None,
        ip_address=get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers),
        detail={"evidence_id": evidence_id, "dispute_status": payload.dispute_status},
    )
    return _ser_outcome(updated)


@router.get("/api/v1/clients/{client_id}/outcomes")
def list_client_outcomes(
    client_id: str,
    settings: SettingsDep,
    ops: OperationsStorageDep,
    ctx: SessionCtxDep,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict[str, Any]]:
    require_client_access(client_id, settings, ctx)
    return [_ser_outcome(o) for o in ops.list_outcomes(client_id, limit=limit)]


@router.get("/api/v1/clients/{client_id}/funnel")
def get_client_conversion_funnel(
    client_id: str,
    settings: SettingsDep,
    ops: OperationsStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    require_client_access(client_id, settings, ctx)
    return ops.compute_conversion_funnel(client_id)


@router.post("/api/v1/admin/operations/sweep", dependencies=[Depends(require_superadmin)])
async def admin_operations_sweep(
    settings: SettingsDep,
    storage: StorageDep,
    support: SupportStorageDep,
    ops: OperationsStorageDep,
) -> dict[str, Any]:
    clients = list_client_configs(settings.client_configs_dir, database_url=settings.database_url)
    scan_reports = [
        scan_tenant_opportunities(
            config=cfg,
            call_storage=storage,
            support_storage=support,
            ops_storage=ops,
        )
        for cfg in clients
    ]
    exec_report = await execute_due_workflows(
        ops_storage=ops,
        settings=settings,
        config_by_client={c.client_id: c for c in clients},
    )
    return {"scans": scan_reports, "execution": exec_report}
