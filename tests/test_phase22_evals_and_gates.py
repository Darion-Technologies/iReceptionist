"""Tests for Phase 22 Digital Twin Evaluations, Agent Knowledge Tool & Phase 35 Release Gates."""

from __future__ import annotations

import asyncio
import json
import shutil
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from ireceptionist.agent.tools import CallContextState, ReceptionistToolset
from ireceptionist.api.app import create_app
from ireceptionist.api.deps import get_evaluation_storage
from ireceptionist.config import load_client_config
from ireceptionist.evals import EvaluationStorage
from ireceptionist.evals.runner import run_tenant_digital_twin_eval
from ireceptionist.integrations import CalendarService, CallStorage, MessagingDispatcher
from ireceptionist.integrations.pg_pool import close_all_pg_pools, pg_connection
from ireceptionist.knowledge import KnowledgeStorage
from ireceptionist.settings import AppSettings, get_settings


def _eval_settings(tmp_path: Path) -> AppSettings:
    configs_dir = tmp_path / "clients"
    configs_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(
        Path("configs/clients/darion_demo_realty.yaml"),
        configs_dir / "darion_demo_realty.yaml",
    )
    return AppSettings(
        _env_file=None,
        app_env="test",
        auth_mode="open",
        active_client_id="darion_demo_realty",
        client_configs_dir=configs_dir,
        database_url="",
    )


def test_digital_twin_eval_runner_and_api_and_release_gates(tmp_path: Path) -> None:
    cfg = _eval_settings(tmp_path)
    eval_store = EvaluationStorage(sqlite_path=str(tmp_path / "evals.db"))
    get_evaluation_storage.cache_clear()

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: cfg
    app.dependency_overrides[get_evaluation_storage] = lambda: eval_store
    client = TestClient(app)

    res = client.post(
        "/api/v1/clients/darion_demo_realty/evaluations/run",
        json={"dataset_version": "v1.0"},
    )
    assert res.status_code == 201
    run = res.json()
    assert run["passed_scenarios"] == 8
    assert run["total_scenarios"] == 8
    assert run["critical_failures"] == 0
    assert run["deployment_allowed"] is True
    assert run["summary"]["synthetic_data_label"] == "SYNTHETIC_DIGITAL_TWIN_EVAL"

    listed = client.get("/api/v1/clients/darion_demo_realty/evaluations")
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    # Breaking inventory/agency prompt grounding triggers critical_failures & blocks deployment
    tenant_cfg = load_client_config("darion_demo_realty", cfg.client_configs_dir)
    broken_cfg = tenant_cfg.model_copy(
        update={
            "agency": tenant_cfg.agency.model_copy(update={"name": ""}),
        }
    )
    broken_eval = run_tenant_digital_twin_eval(broken_cfg)
    assert broken_eval["deployment_allowed"] is False
    assert broken_eval["critical_failures"] >= 1

    gates = client.get("/api/v1/admin/release-gates")
    assert gates.status_code == 200
    assert gates.json()["gates"]["A"]["checks"]["migrations_count"] >= 9


def test_agent_toolset_lookup_business_knowledge_grounding() -> None:
    cfg = load_client_config("darion_demo_realty", Path("configs/clients"))
    kb = KnowledgeStorage()
    draft, _ = kb.ingest_document(
        client_id=cfg.client_id,
        title="Cancellation Terms",
        source_type="policy",
        content_text="Booking deposit is refundable within 7 calendar days upon written request.",
    )
    # Draft is NOT retrievable by agent tool yet
    toolset = ReceptionistToolset(
        config=cfg,
        storage=CallStorage(),
        calendar=CalendarService(),
        messaging=MessagingDispatcher(),
        state=CallContextState(),
        knowledge=kb,
    )
    lookup_fn = next(
        t for t in toolset.as_tools() if getattr(t, "__name__", "") == "lookup_business_knowledge"
    )
    empty_res = json.loads(asyncio.run(lookup_fn(None, "refundable booking deposit")))
    assert empty_res["evidence_chunks"] == []

    # Approved document IS retrievable with version & title provenance
    kb.approve_document(client_id=cfg.client_id, document_id=draft.id)
    found_res = json.loads(asyncio.run(lookup_fn(None, "refundable booking deposit")))
    assert len(found_res["evidence_chunks"]) == 1
    assert found_res["evidence_chunks"][0]["title"] == "Cancellation Terms"


def test_live_postgres_009_evaluations_rls() -> None:
    dsn = get_settings().database_url.strip()
    if not dsn.startswith(("postgresql://", "postgres://")):
        pytest.skip("DATABASE_URL is not configured for live PostgreSQL 009 test.")

    tag = uuid4().hex[:8]
    tenant_a = f"ev_a_{tag}"
    tenant_b = f"ev_b_{tag}"
    evals = EvaluationStorage(database_url=dsn)

    try:
        ra = evals.save_run(
            client_id=tenant_a,
            dataset_version="v1.0",
            agent_version="cfg-111",
            deployment_allowed=True,
            passed_scenarios=8,
            total_scenarios=8,
            critical_failures=0,
            summary={"pass_rate_pct": 100.0},
            scenarios=[],
        )
        rb = evals.save_run(
            client_id=tenant_b,
            dataset_version="v1.0",
            agent_version="cfg-222",
            deployment_allowed=True,
            passed_scenarios=8,
            total_scenarios=8,
            critical_failures=0,
            summary={"pass_rate_pct": 100.0},
            scenarios=[],
        )

        with pg_connection(dsn, tenant_id=tenant_a) as conn, conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_roles WHERE rolname = 'irecep_app'")
            if cur.fetchone() is not None:
                cur.execute("SET LOCAL ROLE irecep_app")
                cur.execute(
                    "SELECT id::text FROM evaluation_runs WHERE id IN (%s::uuid, %s::uuid)",
                    (ra.id, rb.id),
                )
                assert [r[0] for r in cur.fetchall()] == [ra.id]
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    cur.execute(
                        """
                        INSERT INTO evaluation_runs (
                            client_id, agent_version, passed_scenarios, total_scenarios
                        ) VALUES (%s, 'forged', 0, 8)
                        """,
                        (tenant_b,),
                    )
                conn.rollback()
    finally:
        with pg_connection(dsn, tenant_id="*") as conn, conn.cursor() as cur:
            cur.execute(
                "DELETE FROM evaluation_runs WHERE client_id IN (%s, %s)",
                (tenant_a, tenant_b),
            )
            conn.commit()
        close_all_pg_pools()
