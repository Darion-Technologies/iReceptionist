"""FastAPI routes for Phase 10: Evidence-First Tenant Knowledge Ingestion, Approval & Search."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from ireceptionist.api.auth_routes import (
    SessionCtxDep,
    SettingsDep,
    _require_client_admin,
    require_client_access,
    require_superadmin,
)
from ireceptionist.api.deps import EvaluationStorageDep, KnowledgeStorageDep
from ireceptionist.config import ClientConfigNotFoundError, load_client_config
from ireceptionist.evals import EvaluationRunRecord
from ireceptionist.evals.runner import run_tenant_digital_twin_eval
from ireceptionist.knowledge import KnowledgeDocumentRecord, KnowledgeSourceType
from ireceptionist.release_gates import evaluate_release_gates

router = APIRouter()


def _ser_doc(d: KnowledgeDocumentRecord) -> dict[str, Any]:
    out = asdict(d)
    out["approved_at"] = d.approved_at.isoformat() if d.approved_at else None
    out["effective_from"] = d.effective_from.isoformat()
    out["expires_at"] = d.expires_at.isoformat() if d.expires_at else None
    out["created_at"] = d.created_at.isoformat()
    out["updated_at"] = d.updated_at.isoformat()
    return out


class IngestKnowledgeRequest(BaseModel):
    title: str = Field(min_length=2, max_length=160)
    source_type: KnowledgeSourceType = "document"
    source_ref: str = Field(default="", max_length=300)
    content_text: str = Field(min_length=5, max_length=40000)
    effective_from: str | None = None
    expires_at: str | None = None


class ApproveKnowledgeRequest(BaseModel):
    allow_flagged: bool = False


@router.post("/api/v1/clients/{client_id}/knowledge/documents", status_code=201)
def ingest_knowledge_document(
    client_id: str,
    payload: IngestKnowledgeRequest,
    settings: SettingsDep,
    kb: KnowledgeStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    try:
        load_client_config(client_id, settings.client_configs_dir, database_url=settings.database_url)
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    try:
        eff_dt = datetime.fromisoformat(payload.effective_from) if payload.effective_from else None
        exp_dt = datetime.fromisoformat(payload.expires_at) if payload.expires_at else None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid ISO timestamp in effective_from or expires_at.") from exc
    try:
        doc, contradictions = kb.ingest_document(
            client_id=client_id,
            title=payload.title,
            source_type=payload.source_type,
            source_ref=payload.source_ref,
            content_text=payload.content_text,
            effective_from=eff_dt,
            expires_at=exp_dt,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return {
        "document": _ser_doc(doc),
        "contradictions_detected": [
            {
                "id": c.id,
                "topic": c.topic,
                "detail": c.detail,
                "status": c.status,
            }
            for c in contradictions
        ],
    }


@router.post("/api/v1/clients/{client_id}/knowledge/documents/{document_id}/approve")
def approve_knowledge_document(
    client_id: str,
    document_id: str,
    payload: ApproveKnowledgeRequest,
    settings: SettingsDep,
    kb: KnowledgeStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    try:
        updated = kb.approve_document(
            client_id=client_id,
            document_id=document_id,
            approver_user_id=ctx.user.id if ctx.user else None,
            allow_flagged=payload.allow_flagged,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="Knowledge document not found.")
    return _ser_doc(updated)


class UpdateKnowledgeRequest(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=160)
    source_type: KnowledgeSourceType | None = None
    content_text: str | None = Field(default=None, min_length=10, max_length=40000)


@router.patch("/api/v1/clients/{client_id}/knowledge/documents/{document_id}")
def update_knowledge_document(
    client_id: str,
    document_id: str,
    payload: UpdateKnowledgeRequest,
    settings: SettingsDep,
    kb: KnowledgeStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    updated = kb.update_document(
        client_id,
        document_id,
        title=payload.title,
        content_text=payload.content_text,
        source_type=payload.source_type,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Knowledge document not found.")
    return _ser_doc(updated)


@router.delete("/api/v1/clients/{client_id}/knowledge/documents/{document_id}")
def delete_knowledge_document(
    client_id: str,
    document_id: str,
    settings: SettingsDep,
    kb: KnowledgeStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    if not kb.delete_document(client_id, document_id):
        raise HTTPException(status_code=404, detail="Knowledge document not found.")
    return {"deleted": True, "document_id": document_id}


@router.get("/api/v1/clients/{client_id}/knowledge/documents")
def list_knowledge_documents(
    client_id: str,
    settings: SettingsDep,
    kb: KnowledgeStorageDep,
    ctx: SessionCtxDep,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict[str, Any]]:
    require_client_access(client_id, settings, ctx)
    return [_ser_doc(d) for d in kb.list_documents(client_id, limit=limit)]


@router.get("/api/v1/clients/{client_id}/knowledge/contradictions")
def list_knowledge_contradictions(
    client_id: str,
    settings: SettingsDep,
    kb: KnowledgeStorageDep,
    ctx: SessionCtxDep,
) -> list[dict[str, Any]]:
    require_client_access(client_id, settings, ctx)
    return [
        {
            "id": c.id,
            "doc_a_id": c.doc_a_id,
            "doc_b_id": c.doc_b_id,
            "topic": c.topic,
            "detail": c.detail,
            "status": c.status,
            "created_at": c.created_at.isoformat(),
        }
        for c in kb.list_contradictions(client_id)
    ]


@router.get("/api/v1/clients/{client_id}/knowledge/search")
def search_approved_knowledge(
    client_id: str,
    settings: SettingsDep,
    kb: KnowledgeStorageDep,
    ctx: SessionCtxDep,
    q: str = Query(min_length=2, max_length=300),
    limit: int = Query(default=5, ge=1, le=20),
) -> dict[str, Any]:
    require_client_access(client_id, settings, ctx)
    results = kb.retrieve_approved(client_id, q, limit=limit, actor_type="portal_search")
    return {"client_id": client_id, "query": q, "results": results}


def _ser_eval(run: EvaluationRunRecord) -> dict[str, Any]:
    out = asdict(run)
    out["created_at"] = run.created_at.isoformat()
    return out


class RunEvaluationRequest(BaseModel):
    dataset_version: str = Field(default="v1.0", max_length=32)


@router.post("/api/v1/clients/{client_id}/evaluations/run", status_code=201)
def run_digital_twin_evaluation(
    client_id: str,
    payload: RunEvaluationRequest,
    settings: SettingsDep,
    evals: EvaluationStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    try:
        cfg = load_client_config(client_id, settings.client_configs_dir, database_url=settings.database_url)
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    result = run_tenant_digital_twin_eval(cfg, dataset_version=payload.dataset_version)
    saved = evals.save_run(
        client_id=client_id,
        dataset_version=result["dataset_version"],
        agent_version=result["agent_version"],
        deployment_allowed=result["deployment_allowed"],
        passed_scenarios=result["passed_scenarios"],
        total_scenarios=result["total_scenarios"],
        critical_failures=result["critical_failures"],
        summary=result["summary"],
        scenarios=result["scenarios"],
        executed_by_user_id=ctx.user.id if ctx.user else None,
    )
    return _ser_eval(saved)


@router.get("/api/v1/clients/{client_id}/evaluations")
def list_digital_twin_evaluations(
    client_id: str,
    settings: SettingsDep,
    evals: EvaluationStorageDep,
    ctx: SessionCtxDep,
    limit: int = Query(default=20, ge=1, le=100),
) -> list[dict[str, Any]]:
    require_client_access(client_id, settings, ctx)
    return [_ser_eval(r) for r in evals.list_runs(client_id, limit=limit)]


@router.get("/api/v1/admin/release-gates", dependencies=[Depends(require_superadmin)])
def get_admin_release_gates(settings: SettingsDep) -> dict[str, Any]:
    return evaluate_release_gates(settings, close_pools=False)
