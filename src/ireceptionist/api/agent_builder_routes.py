"""FastAPI routes for the Autonomous Prompt-to-Agent Builder."""

from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from ireceptionist.agent.prompt_builder import (
    AgentBlueprint,
    PromptToAgentRequest,
    execute_blueprint_autonomously,
    run_autonomous_prompt_to_agent,
)
from ireceptionist.api.auth_routes import (
    AuthStorageDep,
    SessionCtxDep,
    SettingsDep,
    _require_client_admin,
    require_authenticated_user,
    require_client_access,
)
from ireceptionist.api.deps import (
    EvaluationStorageDep,
    KnowledgeStorageDep,
    PromptBuilderStorageDep,
)
from ireceptionist.config import (
    ClientConfigNotFoundError,
    DuplicateDIDError,
    load_client_config,
)

router = APIRouter()


class ExecutePlannedRunRequest(BaseModel):
    blueprint: AgentBlueprint | None = None


@router.post("/api/v1/agent-builder/autonomous-run", status_code=201)
async def create_autonomous_agent_from_prompt(
    payload: PromptToAgentRequest,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
    kb: KnowledgeStorageDep,
    evals: EvaluationStorageDep,
    prompt_runs: PromptBuilderStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    require_authenticated_user(settings, ctx)

    if payload.client_id:
        if not re.fullmatch(r"[a-z0-9_-]{2,64}", payload.client_id):
            raise HTTPException(
                status_code=422,
                detail="client_id must match [a-z0-9_-]{2,64}.",
            )
        try:
            load_client_config(
                payload.client_id,
                settings.client_configs_dir,
                database_url=settings.database_url,
            )
            _require_client_admin(payload.client_id, settings, ctx)
        except ClientConfigNotFoundError:
            pass

    eff_request = payload.model_copy(
        update={
            "owner_name": payload.owner_name or (ctx.user.full_name if ctx.user else ""),
            "owner_phone": payload.owner_phone or (ctx.user.phone if ctx.user else ""),
            "owner_email": payload.owner_email or (ctx.user.email if ctx.user else ""),
        }
    )
    try:
        record = await run_autonomous_prompt_to_agent(
            request=eff_request,
            settings=settings,
            kb_storage=kb,
            eval_storage=evals,
            auth_store=auth_store,
            user_id=ctx.user.id if ctx.user else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DuplicateDIDError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    saved = prompt_runs.save_run(record)
    return saved.model_dump()


@router.post("/api/v1/agent-builder/runs/{run_id}/execute")
async def execute_planned_agent_run(
    run_id: str,
    payload: ExecutePlannedRunRequest,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
    kb: KnowledgeStorageDep,
    evals: EvaluationStorageDep,
    prompt_runs: PromptBuilderStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    require_authenticated_user(settings, ctx)
    existing = prompt_runs.get_run(run_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Prompt-to-Agent run not found.")

    if settings.auth_mode.lower() == "enforced" and ctx.user and ctx.user.global_role != "superadmin":
        allowed = {m.client_id for m in ctx.memberships}
        if existing.client_id not in allowed and existing.created_by_user_id != ctx.user.id:
            raise HTTPException(status_code=403, detail="Access denied for this Prompt-to-Agent run.")

    existing_cfg = None
    is_new = True
    try:
        existing_cfg = load_client_config(
            existing.client_id,
            settings.client_configs_dir,
            database_url=settings.database_url,
        )
        is_new = False
        _require_client_admin(existing.client_id, settings, ctx)
    except ClientConfigNotFoundError:
        is_new = True

    blueprint = payload.blueprint or existing.blueprint
    if payload.blueprint is not None:
        blueprint = blueprint.model_copy(update={"proposed_client_id": existing.client_id})

    prior_steps = [s for s in existing.steps if s.step_id in {"analyze_prompt", "design_architecture"}]
    record = await execute_blueprint_autonomously(
        run_id=existing.run_id,
        prompt=existing.prompt,
        blueprint=blueprint,
        settings=settings,
        kb_storage=kb,
        eval_storage=evals,
        auth_store=auth_store,
        user_id=ctx.user.id if ctx.user else existing.created_by_user_id,
        is_new_workspace=is_new,
        existing_config=existing_cfg,
        prior_steps=prior_steps,
    )
    saved = prompt_runs.save_run(record)
    return saved.model_dump()


@router.get("/api/v1/agent-builder/runs")
def list_prompt_agent_runs(
    settings: SettingsDep,
    prompt_runs: PromptBuilderStorageDep,
    ctx: SessionCtxDep,
    client_id: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
) -> list[dict[str, Any]]:
    require_authenticated_user(settings, ctx)
    if client_id:
        require_client_access(client_id, settings, ctx)
        return [
            r.model_dump()
            for r in prompt_runs.list_runs(client_id=client_id, limit=limit)
        ]

    allowed_ids: set[str] | None = None
    if settings.auth_mode.lower() == "enforced" and ctx.user and ctx.user.global_role != "superadmin":
        allowed_ids = {m.client_id for m in ctx.memberships}

    return [
        r.model_dump()
        for r in prompt_runs.list_runs(allowed_client_ids=allowed_ids, limit=limit)
    ]


@router.get("/api/v1/agent-builder/runs/{run_id}")
def get_prompt_agent_run(
    run_id: str,
    settings: SettingsDep,
    prompt_runs: PromptBuilderStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    require_authenticated_user(settings, ctx)
    run = prompt_runs.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Prompt-to-Agent run not found.")
    if settings.auth_mode.lower() == "enforced" and ctx.user and ctx.user.global_role != "superadmin":
        allowed = {m.client_id for m in ctx.memberships}
        if run.client_id not in allowed and run.created_by_user_id != ctx.user.id:
            raise HTTPException(status_code=403, detail="Access denied for this Prompt-to-Agent run.")
    return run.model_dump()
