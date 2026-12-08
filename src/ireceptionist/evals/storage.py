"""Phase 22: Digital Twin evaluation storage across PostgreSQL, SQLite, and memory."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from psycopg.rows import dict_row

from ireceptionist.integrations.pg_pool import pg_connection

_SQLITE_EVAL_DDL = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS evaluation_runs (
    id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    dataset_version TEXT NOT NULL DEFAULT 'v1.0',
    agent_version TEXT NOT NULL,
    deployment_allowed INTEGER NOT NULL DEFAULT 0,
    passed_scenarios INTEGER NOT NULL,
    total_scenarios INTEGER NOT NULL,
    critical_failures INTEGER NOT NULL DEFAULT 0,
    summary_json TEXT NOT NULL DEFAULT '{}',
    scenarios_json TEXT NOT NULL DEFAULT '[]',
    executed_by_user_id TEXT,
    created_at TEXT NOT NULL
);
"""


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    dt = datetime.fromisoformat(str(value))
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


@dataclass
class EvaluationRunRecord:
    id: str
    client_id: str
    dataset_version: str
    agent_version: str
    deployment_allowed: bool
    passed_scenarios: int
    total_scenarios: int
    critical_failures: int
    summary: dict[str, Any] = field(default_factory=dict)
    scenarios: list[dict[str, Any]] = field(default_factory=list)
    executed_by_user_id: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class EvaluationStorage:
    """Persists versioned pre-deploy Digital Twin evaluation runs per tenant."""

    def __init__(self, database_url: str = "", sqlite_path: str = "") -> None:
        self._database_url = database_url.strip()
        self._sqlite_path = "" if self._database_url else sqlite_path.strip()
        self._runs: list[EvaluationRunRecord] = []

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
        conn.executescript(_SQLITE_EVAL_DDL)
        return conn

    @staticmethod
    def _row_to_run(r: Any, *, is_sqlite: bool = False) -> EvaluationRunRecord:
        return EvaluationRunRecord(
            id=r["id"] if is_sqlite else str(r["id"]),
            client_id=r["client_id"],
            dataset_version=r["dataset_version"],
            agent_version=r["agent_version"],
            deployment_allowed=bool(r["deployment_allowed"]),
            passed_scenarios=int(r["passed_scenarios"]),
            total_scenarios=int(r["total_scenarios"]),
            critical_failures=int(r["critical_failures"]),
            summary=(
                json.loads(r["summary_json"] or "{}")
                if is_sqlite
                else dict(r["summary"] or {})
            ),
            scenarios=(
                json.loads(r["scenarios_json"] or "[]")
                if is_sqlite
                else list(r["scenarios"] or [])
            ),
            executed_by_user_id=(
                r["executed_by_user_id"]
                if is_sqlite
                else (str(r["executed_by_user_id"]) if r["executed_by_user_id"] else None)
            ),
            created_at=_parse_dt(r["created_at"]),
        )

    def save_run(
        self,
        *,
        client_id: str,
        dataset_version: str,
        agent_version: str,
        deployment_allowed: bool,
        passed_scenarios: int,
        total_scenarios: int,
        critical_failures: int,
        summary: dict[str, Any],
        scenarios: list[dict[str, Any]],
        executed_by_user_id: str | None = None,
    ) -> EvaluationRunRecord:
        rid = str(uuid4())
        now = datetime.now(UTC)

        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    INSERT INTO evaluation_runs (
                        id, client_id, dataset_version, agent_version, deployment_allowed,
                        passed_scenarios, total_scenarios, critical_failures,
                        summary, scenarios, executed_by_user_id, created_at
                    ) VALUES (
                        %s::uuid, %s, %s, %s, %s,
                        %s, %s, %s,
                        %s::jsonb, %s::jsonb, %s::uuid, %s
                    ) RETURNING *
                    """,
                    (
                        rid,
                        client_id,
                        dataset_version,
                        agent_version,
                        deployment_allowed,
                        passed_scenarios,
                        total_scenarios,
                        critical_failures,
                        json.dumps(summary),
                        json.dumps(scenarios),
                        executed_by_user_id,
                        now,
                    ),
                )
                r = cur.fetchone()
                conn.commit()
                return self._row_to_run(r)

        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO evaluation_runs (
                        id, client_id, dataset_version, agent_version, deployment_allowed,
                        passed_scenarios, total_scenarios, critical_failures,
                        summary_json, scenarios_json, executed_by_user_id, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        rid,
                        client_id,
                        dataset_version,
                        agent_version,
                        int(deployment_allowed),
                        passed_scenarios,
                        total_scenarios,
                        critical_failures,
                        json.dumps(summary),
                        json.dumps(scenarios),
                        executed_by_user_id,
                        now.isoformat(),
                    ),
                )
                conn.commit()
                r = conn.execute("SELECT * FROM evaluation_runs WHERE id = ?", (rid,)).fetchone()
                return self._row_to_run(r, is_sqlite=True)

        rec = EvaluationRunRecord(
            id=rid,
            client_id=client_id,
            dataset_version=dataset_version,
            agent_version=agent_version,
            deployment_allowed=deployment_allowed,
            passed_scenarios=passed_scenarios,
            total_scenarios=total_scenarios,
            critical_failures=critical_failures,
            summary=summary,
            scenarios=scenarios,
            executed_by_user_id=executed_by_user_id,
            created_at=now,
        )
        self._runs.append(rec)
        return rec

    def list_runs(self, client_id: str, limit: int = 25) -> list[EvaluationRunRecord]:
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    "SELECT * FROM evaluation_runs WHERE client_id = %s ORDER BY created_at DESC LIMIT %s",
                    (client_id, limit),
                )
                return [self._row_to_run(r) for r in cur.fetchall()]
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                rows = conn.execute(
                    "SELECT * FROM evaluation_runs WHERE client_id = ? ORDER BY created_at DESC LIMIT ?",
                    (client_id, limit),
                ).fetchall()
                return [self._row_to_run(r, is_sqlite=True) for r in rows]
        items = [r for r in self._runs if r.client_id == client_id]
        return list(reversed(items[-limit:]))
