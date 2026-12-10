"""Storage backend for Autonomous Prompt-to-Agent builder runs."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from psycopg.rows import dict_row

from ireceptionist.agent.prompt_builder import PromptToAgentRunRecord
from ireceptionist.integrations.pg_pool import pg_connection

_SQLITE_PROMPT_RUNS_DDL = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS prompt_agent_runs (
    id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    prompt TEXT NOT NULL,
    status TEXT NOT NULL,
    planner_mode TEXT NOT NULL,
    blueprint_json TEXT NOT NULL,
    steps_json TEXT NOT NULL,
    evaluation_json TEXT,
    agent_version TEXT NOT NULL DEFAULT '',
    instructions_preview TEXT NOT NULL DEFAULT '',
    links_json TEXT NOT NULL DEFAULT '{}',
    created_by_user_id TEXT,
    created_at TEXT NOT NULL,
    completed_at TEXT
);
"""


class PromptBuilderStorage:
    """Persists Prompt-to-Agent planning and execution runs across PostgreSQL, SQLite, and memory."""

    def __init__(self, database_url: str = "", sqlite_path: str = "") -> None:
        self._database_url = database_url.strip()
        self._sqlite_path = "" if self._database_url else sqlite_path.strip()
        self._runs: dict[str, PromptToAgentRunRecord] = {}

    @property
    def is_postgres_enabled(self) -> bool:
        return bool(self._database_url)

    @property
    def is_sqlite_enabled(self) -> bool:
        return bool(self._sqlite_path)

    def _sqlite_conn(self) -> sqlite3.Connection:
        db_file = Path(self._sqlite_path)
        db_file.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_file), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.executescript(_SQLITE_PROMPT_RUNS_DDL)
        return conn

    @staticmethod
    def _row_to_record(r: Any, *, is_sqlite: bool = False) -> PromptToAgentRunRecord:
        def _j(val: Any, default: Any) -> Any:
            if val is None:
                return default
            if is_sqlite:
                return json.loads(val) if isinstance(val, str) else val
            return val

        created_at = r["created_at"]
        completed_at = r["completed_at"]
        return PromptToAgentRunRecord.model_validate(
            {
                "run_id": r["id"] if is_sqlite else str(r["id"]),
                "client_id": r["client_id"],
                "prompt": r["prompt"],
                "status": r["status"],
                "planner_mode": r["planner_mode"],
                "blueprint": _j(r["blueprint_json"] if is_sqlite else r["blueprint"], {}),
                "steps": _j(r["steps_json"] if is_sqlite else r["steps"], []),
                "evaluation": _j(r["evaluation_json"] if is_sqlite else r["evaluation"], None),
                "agent_version": r["agent_version"] or "",
                "instructions_preview": r["instructions_preview"] or "",
                "links": _j(r["links_json"] if is_sqlite else r["links"], {}),
                "created_by_user_id": (
                    r["created_by_user_id"]
                    if is_sqlite
                    else (str(r["created_by_user_id"]) if r["created_by_user_id"] else None)
                ),
                "created_at": created_at if isinstance(created_at, str) else created_at.isoformat(),
                "completed_at": (
                    completed_at
                    if completed_at is None or isinstance(completed_at, str)
                    else completed_at.isoformat()
                ),
            }
        )

    def save_run(self, record: PromptToAgentRunRecord) -> PromptToAgentRunRecord:
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=record.client_id) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    INSERT INTO prompt_agent_runs (
                        id, client_id, prompt, status, planner_mode,
                        blueprint, steps, evaluation, agent_version,
                        instructions_preview, links, created_by_user_id,
                        created_at, completed_at
                    ) VALUES (
                        %s::uuid, %s, %s, %s, %s,
                        %s::jsonb, %s::jsonb, %s::jsonb, %s,
                        %s, %s::jsonb, %s::uuid,
                        %s, %s
                    )
                    ON CONFLICT (id) DO UPDATE SET
                        status = EXCLUDED.status,
                        blueprint = EXCLUDED.blueprint,
                        steps = EXCLUDED.steps,
                        evaluation = EXCLUDED.evaluation,
                        agent_version = EXCLUDED.agent_version,
                        instructions_preview = EXCLUDED.instructions_preview,
                        links = EXCLUDED.links,
                        completed_at = EXCLUDED.completed_at
                    RETURNING *
                    """,
                    (
                        record.run_id,
                        record.client_id,
                        record.prompt,
                        record.status,
                        record.planner_mode,
                        json.dumps(record.blueprint.model_dump(mode="json")),
                        json.dumps([s.model_dump(mode="json") for s in record.steps]),
                        json.dumps(record.evaluation) if record.evaluation is not None else None,
                        record.agent_version,
                        record.instructions_preview,
                        json.dumps(record.links),
                        record.created_by_user_id,
                        record.created_at,
                        record.completed_at,
                    ),
                )
                row = cur.fetchone()
                conn.commit()
                return self._row_to_record(row)

        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO prompt_agent_runs (
                        id, client_id, prompt, status, planner_mode,
                        blueprint_json, steps_json, evaluation_json, agent_version,
                        instructions_preview, links_json, created_by_user_id,
                        created_at, completed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record.run_id,
                        record.client_id,
                        record.prompt,
                        record.status,
                        record.planner_mode,
                        json.dumps(record.blueprint.model_dump(mode="json")),
                        json.dumps([s.model_dump(mode="json") for s in record.steps]),
                        json.dumps(record.evaluation) if record.evaluation is not None else None,
                        record.agent_version,
                        record.instructions_preview,
                        json.dumps(record.links),
                        record.created_by_user_id,
                        record.created_at,
                        record.completed_at,
                    ),
                )
                conn.commit()
            return record

        self._runs[record.run_id] = record
        return record

    def get_run(self, run_id: str) -> PromptToAgentRunRecord | None:
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id="*", read_only=True) as conn,
                conn.cursor() as cur,
            ):
                cur.execute("SELECT * FROM prompt_agent_runs WHERE id = %s::uuid", (run_id,))
                row = cur.fetchone()
                return self._row_to_record(row) if row else None

        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                row = conn.execute("SELECT * FROM prompt_agent_runs WHERE id = ?", (run_id,)).fetchone()
                return self._row_to_record(row, is_sqlite=True) if row else None

        return self._runs.get(run_id)

    def list_runs(
        self,
        *,
        client_id: str | None = None,
        allowed_client_ids: set[str] | None = None,
        limit: int = 20,
    ) -> list[PromptToAgentRunRecord]:
        if self.is_postgres_enabled:
            tenant_scope = client_id if client_id else "*"
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=tenant_scope, read_only=True) as conn,
                conn.cursor() as cur,
            ):
                if client_id:
                    cur.execute(
                        "SELECT * FROM prompt_agent_runs WHERE client_id = %s ORDER BY created_at DESC LIMIT %s",
                        (client_id, limit),
                    )
                else:
                    cur.execute(
                        "SELECT * FROM prompt_agent_runs ORDER BY created_at DESC LIMIT %s",
                        (limit * 3,),
                    )
                records = [self._row_to_record(r) for r in cur.fetchall()]
        elif self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                if client_id:
                    rows = conn.execute(
                        "SELECT * FROM prompt_agent_runs WHERE client_id = ? ORDER BY created_at DESC LIMIT ?",
                        (client_id, limit),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT * FROM prompt_agent_runs ORDER BY created_at DESC LIMIT ?",
                        (limit * 3,),
                    ).fetchall()
                records = [self._row_to_record(r, is_sqlite=True) for r in rows]
        else:
            records = sorted(self._runs.values(), key=lambda r: r.created_at, reverse=True)
            if client_id:
                records = [r for r in records if r.client_id == client_id]

        if allowed_client_ids is not None:
            records = [r for r in records if r.client_id in allowed_client_ids]
        return records[:limit]
