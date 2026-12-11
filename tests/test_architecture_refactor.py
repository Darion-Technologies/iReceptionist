"""Regression tests for SQLite schema helper, SPA catch-all routing, and DI consolidation."""

from __future__ import annotations

import shutil
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Self

import pytest
from fastapi.testclient import TestClient

from ireceptionist.agent.prompt_builder import AgentBlueprint, PromptToAgentRunRecord
from ireceptionist.agent.prompt_storage import PromptBuilderStorage
from ireceptionist.api import auth_routes, billing_routes, deps, support_routes
from ireceptionist.api.app import create_app
from ireceptionist.integrations.sqlite_helpers import ensure_sqlite_schema, open_sqlite
from ireceptionist.integrations.support_storage import SupportStorage
from ireceptionist.knowledge.storage import KnowledgeStorage
from ireceptionist.operations.storage import OperationsStorage
from ireceptionist.settings import AppSettings, get_settings


def test_sqlite_helper_runs_ddl_once_per_path_and_hash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_file = tmp_path / "nested" / "cached.db"
    ddl_v1 = "CREATE TABLE IF NOT EXISTS items (id INTEGER PRIMARY KEY, name TEXT);"
    ddl_v2 = "CREATE TABLE IF NOT EXISTS items (id INTEGER PRIMARY KEY, name TEXT, tag TEXT);"
    cache: set[tuple[str, int]] = set()
    calls = 0

    real_connect = sqlite3.connect

    class _CountingConn:
        def __init__(self, inner: sqlite3.Connection) -> None:
            self._inner = inner

        def executescript(self, sql: str) -> sqlite3.Cursor:
            nonlocal calls
            calls += 1
            return self._inner.executescript(sql)

        def __getattr__(self, name: str) -> object:
            return getattr(self._inner, name)

        def __enter__(self) -> Self:
            self._inner.__enter__()
            return self

        def __exit__(self, *args: object) -> bool | None:
            return self._inner.__exit__(*args)

    def _counting_connect(*args: object, **kwargs: object) -> _CountingConn:
        return _CountingConn(real_connect(*args, **kwargs))

    monkeypatch.setattr(sqlite3, "connect", _counting_connect)

    # Concurrent opens with same path + DDL should only run executescript once.
    def _worker() -> None:
        with open_sqlite(db_file, ddl_v1, initialized_paths=cache) as conn:
            conn.execute("INSERT INTO items (name) VALUES ('ok')")
            conn.commit()

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(lambda _: _worker(), range(6)))

    assert calls == 1

    # Different DDL hash triggers re-init.
    with open_sqlite(db_file, ddl_v2, initialized_paths=cache) as conn:
        assert conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 6
    assert calls == 2

    # Deleting the file triggers re-init even if key was cached.
    db_file.unlink()
    with open_sqlite(db_file, ddl_v1, initialized_paths=cache) as conn:
        assert conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 0
    assert calls == 3

    # :memory: is never skipped.
    mem = real_connect(":memory:")
    ensure_sqlite_schema(mem, Path(":memory:"), ddl_v1, initialized_paths=cache)
    ensure_sqlite_schema(mem, Path(":memory:"), ddl_v1, initialized_paths=cache)
    mem.close()


def test_storages_use_shared_sqlite_helper_cleanly(tmp_path: Path) -> None:
    db_path = str(tmp_path / "shared_backends.db")

    ops = OperationsStorage(sqlite_path=db_path)
    opp, created = ops.upsert_opportunity(
        client_id="tenant_a",
        customer_id="+919848000001",
        source_event_type="missed_call",
        source_entity_id="call_1",
        detection_rule="missed_call_sla",
        detection_evidence={"status": "missed"},
        priority="p1",
        state="detected",
        assigned_employee="RM",
        recovery_deadline=None,
        allowed_actions=["send_sms"],
        policy_requirements={},
    )
    assert created is True
    assert len(ops.list_opportunities("tenant_a")) == 1
    assert ops.list_opportunities("tenant_a")[0].id == opp.id

    kb = KnowledgeStorage(sqlite_path=db_path)
    doc, _ = kb.ingest_document(
        client_id="tenant_a",
        title="Pricing FAQ",
        source_type="faq",
        content_text="Starting price is INR 55 Lakhs for corner plots.",
    )
    assert doc.status == "draft"
    assert len(kb.list_documents("tenant_a")) == 1

    sup = SupportStorage(sqlite_path=db_path)
    ticket = sup.create_ticket(
        client_id="tenant_a",
        category="voice_tuning",
        priority="p2",
        subject="Pronunciation tweak",
        description="Please update Telugu greeting.",
    )
    assert len(sup.list_tickets(client_id="tenant_a")) == 1
    assert sup.list_tickets(client_id="tenant_a")[0].id == ticket.id

    pb = PromptBuilderStorage(sqlite_path=db_path)
    run = PromptToAgentRunRecord(
        run_id="run-1",
        client_id="tenant_a",
        prompt="Build receptionist",
        status="planned",
        planner_mode="deterministic",
        blueprint=AgentBlueprint(
            proposed_client_id="tenant_a",
            agency_name="Tenant A",
            city="Hyderabad",
        ),
        steps=[],
        created_at="2026-12-10T15:00:00+00:00",
    )
    pb.save_run(run)
    assert pb.get_run("run-1") is not None


def test_spa_catch_all_and_strict_json_404_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shutil.copytree("configs/clients", tmp_path / "clients")
    test_settings = AppSettings(
        _env_file=None,
        app_env="test",
        auth_mode="enforced",
        auth_session_secret="test-secret-key-at-least-24-chars",
        client_configs_dir=tmp_path / "clients",
        sqlite_db_path=tmp_path / "spa_test.db",
        database_url="",
    )
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: test_settings
    client = TestClient(app)

    # SPA routes (including unknown tenant IDs under /client/*) serve HTML 200 without leaking existence.
    for path in ("/", "/pricing", "/demo/any-client", "/admin", "/client/nonexistent_tenant_xyz"):
        res = client.get(path)
        assert res.status_code == 200, path
        assert "text/html" in res.headers["content-type"]

    assert "Superadmin Control Plane" in client.get("/admin").text
    assert "Site Visit Schedule" in client.get("/client/nonexistent_tenant_xyz").text

    # Non-SPA API/telephony/static/docs paths must return strict JSON 404.
    for path in (
        "/api/v1/does-not-exist",
        "/api",
        "/telephony/unknown-provider",
        "/assets/missing-bundle.js",
        "/fonts/missing-font.woff2",
        "/docs/nonexistent",
        "/redoc/nonexistent",
    ):
        res = client.get(path)
        assert res.status_code == 404, path
        assert "application/json" in res.headers["content-type"]
        assert "detail" in res.json()

    # Also verify /assets/* and /fonts/* return strict JSON 404 when FRONTEND_DIST_DIR has no static mounts.
    monkeypatch.setattr(sys.modules["ireceptionist.api.app"], "FRONTEND_DIST_DIR", tmp_path / "missing_dist")
    app_no_dist = create_app()
    app_no_dist.dependency_overrides[get_settings] = lambda: test_settings
    client_no_dist = TestClient(app_no_dist)
    for path in ("/assets/missing.js", "/fonts/missing.woff2"):
        res = client_no_dist.get(path)
        assert res.status_code == 404
        assert "application/json" in res.headers["content-type"]


def test_di_consolidation_reexports_and_operations_bi_override(tmp_path: Path) -> None:
    assert auth_routes.get_auth_storage is deps.get_auth_storage
    assert billing_routes.get_billing_storage is deps.get_billing_storage
    assert support_routes.get_support_storage is deps.get_support_storage

    shutil.copytree("configs/clients", tmp_path / "clients")
    test_settings = AppSettings(
        _env_file=None,
        app_env="test",
        auth_mode="open",
        client_configs_dir=tmp_path / "clients",
        sqlite_db_path=tmp_path / "di_test.db",
        database_url="",
    )

    class _StubBilling:
        def get_client_usage_summary(self, client_id: str) -> dict[str, object]:
            return {"usage": {"estimated_cogs_inr": 120.5, "overage_inr": 29.5}}

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[deps.get_billing_storage] = lambda: _StubBilling()

    client = TestClient(app)
    res = client.get("/api/v1/clients/darion_demo_realty/bi")
    assert res.status_code == 200, res.text
    assert res.json()["metrics"]["communication_expenditure_inr"] == 150.0
