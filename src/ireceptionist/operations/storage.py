"""Durable PostgreSQL / SQLite / memory repository for Phases 14-16."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from psycopg.rows import dict_row

from ireceptionist.integrations.pg_pool import pg_connection, pg_pipeline
from ireceptionist.integrations.sqlite_helpers import open_sqlite
from ireceptionist.operations.policies import RECOVERY_CONFIRMING_STAGES

_SQLITE_OPS_DDL = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS opportunities (
    id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    customer_id TEXT NOT NULL DEFAULT '',
    source_event_type TEXT NOT NULL,
    source_entity_id TEXT NOT NULL,
    dedup_key TEXT NOT NULL UNIQUE,
    detection_rule TEXT NOT NULL,
    detection_evidence_json TEXT NOT NULL DEFAULT '{}',
    priority TEXT NOT NULL DEFAULT 'p2',
    state TEXT NOT NULL DEFAULT 'detected',
    assigned_employee TEXT NOT NULL DEFAULT '',
    recovery_deadline TEXT,
    allowed_actions_json TEXT NOT NULL DEFAULT '[]',
    policy_requirements_json TEXT NOT NULL DEFAULT '{}',
    attempt_history_json TEXT NOT NULL DEFAULT '[]',
    potential_value_inr REAL NOT NULL DEFAULT 0,
    outcome_evidence_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workflow_runs (
    id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    workflow_type TEXT NOT NULL,
    definition_version TEXT NOT NULL DEFAULT '1.0',
    opportunity_id TEXT,
    idempotency_key TEXT NOT NULL UNIQUE,
    input_payload_json TEXT NOT NULL DEFAULT '{}',
    state TEXT NOT NULL DEFAULT 'scheduled',
    action_tier INTEGER NOT NULL DEFAULT 3,
    approval_required INTEGER NOT NULL DEFAULT 0,
    approved_by_user_id TEXT,
    approved_at TEXT,
    scheduled_for TEXT NOT NULL,
    timeout_seconds INTEGER NOT NULL DEFAULT 300,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    concurrency_key TEXT NOT NULL DEFAULT '',
    last_error TEXT NOT NULL DEFAULT '',
    compensation_state TEXT NOT NULL DEFAULT 'none',
    audit_history_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS outcome_evidence (
    id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    opportunity_id TEXT,
    workflow_run_id TEXT,
    stage TEXT NOT NULL,
    evidence_source TEXT NOT NULL,
    confidence TEXT NOT NULL DEFAULT 'medium',
    attribution_key TEXT NOT NULL UNIQUE,
    verified_value_inr REAL NOT NULL DEFAULT 0,
    provenance_json TEXT NOT NULL DEFAULT '{}',
    dispute_status TEXT NOT NULL DEFAULT 'none',
    superseded_by_id TEXT,
    recorded_at TEXT NOT NULL
);
"""


def _parse_dt(val: Any) -> datetime:
    if isinstance(val, datetime):
        return val if val.tzinfo else val.replace(tzinfo=UTC)
    dt = datetime.fromisoformat(str(val))
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


@dataclass
class OpportunityRecord:
    id: str
    client_id: str
    customer_id: str
    source_event_type: str
    source_entity_id: str
    dedup_key: str
    detection_rule: str
    detection_evidence: dict[str, Any] = field(default_factory=dict)
    priority: str = "p2"
    state: str = "detected"
    assigned_employee: str = ""
    recovery_deadline: datetime | None = None
    allowed_actions: list[str] = field(default_factory=list)
    policy_requirements: dict[str, Any] = field(default_factory=dict)
    attempt_history: list[dict[str, Any]] = field(default_factory=list)
    potential_value_inr: float = 0.0
    outcome_evidence: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class WorkflowRunRecord:
    id: str
    client_id: str
    workflow_type: str
    definition_version: str
    opportunity_id: str | None
    idempotency_key: str
    input_payload: dict[str, Any] = field(default_factory=dict)
    state: str = "scheduled"
    action_tier: int = 3
    approval_required: bool = False
    approved_by_user_id: str | None = None
    approved_at: datetime | None = None
    scheduled_for: datetime = field(default_factory=lambda: datetime.now(UTC))
    timeout_seconds: int = 300
    attempt_count: int = 0
    max_attempts: int = 3
    concurrency_key: str = ""
    last_error: str = ""
    compensation_state: str = "none"
    audit_history: list[dict[str, Any]] = field(default_factory=list)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class OutcomeEvidenceRecord:
    id: str
    client_id: str
    opportunity_id: str | None
    workflow_run_id: str | None
    stage: str
    evidence_source: str
    confidence: str
    attribution_key: str
    verified_value_inr: float = 0.0
    provenance: dict[str, Any] = field(default_factory=dict)
    dispute_status: str = "none"
    superseded_by_id: str | None = None
    recorded_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class OperationsStorage:
    """Tenant-scoped durable storage for opportunities, workflow runs, and outcome evidence."""

    def __init__(self, database_url: str = "", sqlite_path: str = "") -> None:
        self._database_url = database_url.strip()
        self._sqlite_path = "" if self._database_url else sqlite_path.strip()
        self._opportunities: dict[str, OpportunityRecord] = {}
        self._workflows: dict[str, WorkflowRunRecord] = {}
        self._outcomes: dict[str, OutcomeEvidenceRecord] = {}

    @property
    def is_postgres_enabled(self) -> bool:
        return bool(self._database_url)

    @property
    def is_sqlite_enabled(self) -> bool:
        return bool(self._sqlite_path)

    def _sqlite_conn(self) -> sqlite3.Connection:
        return open_sqlite(Path(self._sqlite_path), _SQLITE_OPS_DDL)

    @staticmethod
    def _row_to_opp(r: Any, *, is_sqlite: bool = False) -> OpportunityRecord:
        return OpportunityRecord(
            id=r["id"] if is_sqlite else str(r["id"]),
            client_id=r["client_id"],
            customer_id=r["customer_id"] or "",
            source_event_type=r["source_event_type"],
            source_entity_id=r["source_entity_id"],
            dedup_key=r["dedup_key"],
            detection_rule=r["detection_rule"],
            detection_evidence=(
                json.loads(r["detection_evidence_json"] or "{}")
                if is_sqlite
                else dict(r["detection_evidence"] or {})
            ),
            priority=r["priority"],
            state=r["state"],
            assigned_employee=r["assigned_employee"] or "",
            recovery_deadline=_parse_dt(r["recovery_deadline"]) if r["recovery_deadline"] else None,
            allowed_actions=(
                json.loads(r["allowed_actions_json"] or "[]")
                if is_sqlite
                else list(r["allowed_actions"] or [])
            ),
            policy_requirements=(
                json.loads(r["policy_requirements_json"] or "{}")
                if is_sqlite
                else dict(r["policy_requirements"] or {})
            ),
            attempt_history=(
                json.loads(r["attempt_history_json"] or "[]")
                if is_sqlite
                else list(r["attempt_history"] or [])
            ),
            potential_value_inr=float(r["potential_value_inr"] or 0.0),
            outcome_evidence=(
                json.loads(r["outcome_evidence_json"] or "{}")
                if is_sqlite
                else dict(r["outcome_evidence"] or {})
            ),
            created_at=_parse_dt(r["created_at"]),
            updated_at=_parse_dt(r["updated_at"]),
        )

    @staticmethod
    def _row_to_wf(r: Any, *, is_sqlite: bool = False) -> WorkflowRunRecord:
        return WorkflowRunRecord(
            id=r["id"] if is_sqlite else str(r["id"]),
            client_id=r["client_id"],
            workflow_type=r["workflow_type"],
            definition_version=r["definition_version"],
            opportunity_id=(
                r["opportunity_id"]
                if is_sqlite
                else (str(r["opportunity_id"]) if r["opportunity_id"] else None)
            ),
            idempotency_key=r["idempotency_key"],
            input_payload=(
                json.loads(r["input_payload_json"] or "{}")
                if is_sqlite
                else dict(r["input_payload"] or {})
            ),
            state=r["state"],
            action_tier=int(r["action_tier"]),
            approval_required=bool(r["approval_required"]),
            approved_by_user_id=(
                r["approved_by_user_id"]
                if is_sqlite
                else (str(r["approved_by_user_id"]) if r["approved_by_user_id"] else None)
            ),
            approved_at=_parse_dt(r["approved_at"]) if r["approved_at"] else None,
            scheduled_for=_parse_dt(r["scheduled_for"]),
            timeout_seconds=int(r["timeout_seconds"]),
            attempt_count=int(r["attempt_count"]),
            max_attempts=int(r["max_attempts"]),
            concurrency_key=r["concurrency_key"] or "",
            last_error=r["last_error"] or "",
            compensation_state=r["compensation_state"] or "none",
            audit_history=(
                json.loads(r["audit_history_json"] or "[]")
                if is_sqlite
                else list(r["audit_history"] or [])
            ),
            created_at=_parse_dt(r["created_at"]),
            updated_at=_parse_dt(r["updated_at"]),
        )

    @staticmethod
    def _row_to_outcome(r: Any, *, is_sqlite: bool = False) -> OutcomeEvidenceRecord:
        return OutcomeEvidenceRecord(
            id=r["id"] if is_sqlite else str(r["id"]),
            client_id=r["client_id"],
            opportunity_id=(
                r["opportunity_id"]
                if is_sqlite
                else (str(r["opportunity_id"]) if r["opportunity_id"] else None)
            ),
            workflow_run_id=(
                r["workflow_run_id"]
                if is_sqlite
                else (str(r["workflow_run_id"]) if r["workflow_run_id"] else None)
            ),
            stage=r["stage"],
            evidence_source=r["evidence_source"],
            confidence=r["confidence"],
            attribution_key=r["attribution_key"],
            verified_value_inr=float(r["verified_value_inr"] or 0.0),
            provenance=(
                json.loads(r["provenance_json"] or "{}")
                if is_sqlite
                else dict(r["provenance"] or {})
            ),
            dispute_status=r["dispute_status"] or "none",
            superseded_by_id=(
                r["superseded_by_id"]
                if is_sqlite
                else (str(r["superseded_by_id"]) if r["superseded_by_id"] else None)
            ),
            recorded_at=_parse_dt(r["recorded_at"]),
        )

    def upsert_opportunity(
        self,
        *,
        client_id: str,
        customer_id: str,
        source_event_type: str,
        source_entity_id: str,
        detection_rule: str,
        detection_evidence: dict[str, Any],
        priority: str,
        state: str,
        assigned_employee: str,
        recovery_deadline: datetime | None,
        allowed_actions: list[str],
        policy_requirements: dict[str, Any],
        potential_value_inr: float = 0.0,
    ) -> tuple[OpportunityRecord, bool]:
        """Insert a detected opportunity idempotently by `dedup_key`. Returns `(record, created)`."""
        dedup_key = f"{client_id}:{source_event_type}:{source_entity_id}"
        oid = str(uuid4())
        now = datetime.now(UTC)

        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    INSERT INTO opportunities (
                        id, client_id, customer_id, source_event_type, source_entity_id,
                        dedup_key, detection_rule, detection_evidence, priority, state,
                        assigned_employee, recovery_deadline, allowed_actions, policy_requirements,
                        attempt_history, potential_value_inr, outcome_evidence, created_at, updated_at
                    ) VALUES (
                        %s::uuid, %s, %s, %s, %s,
                        %s, %s, %s::jsonb, %s, %s,
                        %s, %s, %s::jsonb, %s::jsonb,
                        '[]'::jsonb, %s, '{}'::jsonb, %s, %s
                    )
                    ON CONFLICT (dedup_key) DO NOTHING
                    RETURNING *
                    """,
                    (
                        oid,
                        client_id,
                        customer_id,
                        source_event_type,
                        source_entity_id,
                        dedup_key,
                        detection_rule,
                        json.dumps(detection_evidence),
                        priority,
                        state,
                        assigned_employee,
                        recovery_deadline,
                        json.dumps(allowed_actions),
                        json.dumps(policy_requirements),
                        potential_value_inr,
                        now,
                        now,
                    ),
                )
                row = cur.fetchone()
                if row:
                    conn.commit()
                    return self._row_to_opp(row), True
                cur.execute("SELECT * FROM opportunities WHERE dedup_key = %s", (dedup_key,))
                existing = cur.fetchone()
                conn.commit()
                return self._row_to_opp(existing), False

        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                existing = conn.execute(
                    "SELECT * FROM opportunities WHERE dedup_key = ?", (dedup_key,)
                ).fetchone()
                if existing:
                    return self._row_to_opp(existing, is_sqlite=True), False
                conn.execute(
                    """
                    INSERT INTO opportunities (
                        id, client_id, customer_id, source_event_type, source_entity_id,
                        dedup_key, detection_rule, detection_evidence_json, priority, state,
                        assigned_employee, recovery_deadline, allowed_actions_json, policy_requirements_json,
                        attempt_history_json, potential_value_inr, outcome_evidence_json, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', ?, '{}', ?, ?)
                    """,
                    (
                        oid,
                        client_id,
                        customer_id,
                        source_event_type,
                        source_entity_id,
                        dedup_key,
                        detection_rule,
                        json.dumps(detection_evidence),
                        priority,
                        state,
                        assigned_employee,
                        recovery_deadline.isoformat() if recovery_deadline else None,
                        json.dumps(allowed_actions),
                        json.dumps(policy_requirements),
                        potential_value_inr,
                        now.isoformat(),
                        now.isoformat(),
                    ),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM opportunities WHERE id = ?", (oid,)).fetchone()
                return self._row_to_opp(row, is_sqlite=True), True

        for rec in self._opportunities.values():
            if rec.dedup_key == dedup_key:
                return rec, False
        rec = OpportunityRecord(
            id=oid,
            client_id=client_id,
            customer_id=customer_id,
            source_event_type=source_event_type,
            source_entity_id=source_entity_id,
            dedup_key=dedup_key,
            detection_rule=detection_rule,
            detection_evidence=detection_evidence,
            priority=priority,
            state=state,
            assigned_employee=assigned_employee,
            recovery_deadline=recovery_deadline,
            allowed_actions=allowed_actions,
            policy_requirements=policy_requirements,
            potential_value_inr=potential_value_inr,
            created_at=now,
            updated_at=now,
        )
        self._opportunities[oid] = rec
        return rec, True

    def get_opportunity(self, client_id: str, opportunity_id: str) -> OpportunityRecord | None:
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    "SELECT * FROM opportunities WHERE client_id = %s AND id = %s::uuid",
                    (client_id, opportunity_id),
                )
                r = cur.fetchone()
                return self._row_to_opp(r) if r else None
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                r = conn.execute(
                    "SELECT * FROM opportunities WHERE client_id = ? AND id = ?",
                    (client_id, opportunity_id),
                ).fetchone()
                return self._row_to_opp(r, is_sqlite=True) if r else None
        rec = self._opportunities.get(opportunity_id)
        return rec if rec and rec.client_id == client_id else None

    def list_opportunities(self, client_id: str, limit: int = 100) -> list[OpportunityRecord]:
        if self.is_postgres_enabled:
            with pg_pipeline(
                self._database_url, row_factory=dict_row, tenant_id=client_id
            ) as conn:
                q = conn.execute(
                    "SELECT * FROM opportunities WHERE client_id = %s ORDER BY priority ASC, created_at DESC LIMIT %s",
                    (client_id, limit),
                )
            return [self._row_to_opp(r) for r in q.fetchall()]
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                rows = conn.execute(
                    "SELECT * FROM opportunities WHERE client_id = ? ORDER BY priority ASC, created_at DESC LIMIT ?",
                    (client_id, limit),
                ).fetchall()
                return [self._row_to_opp(r, is_sqlite=True) for r in rows]
        items = [o for o in self._opportunities.values() if o.client_id == client_id]
        items.sort(key=lambda o: (o.priority, -o.created_at.timestamp()))
        return items[:limit]

    def update_opportunity(
        self,
        *,
        client_id: str,
        opportunity_id: str,
        state: str | None = None,
        attempt_entry: dict[str, Any] | None = None,
        outcome_evidence: dict[str, Any] | None = None,
    ) -> OpportunityRecord | None:
        opp = self.get_opportunity(client_id, opportunity_id)
        if opp is None:
            return None
        next_state = state or opp.state
        attempts = list(opp.attempt_history)
        if attempt_entry is not None:
            attempts.append({"at": datetime.now(UTC).isoformat(), **attempt_entry})
        next_outcome = {**opp.outcome_evidence, **(outcome_evidence or {})}
        now = datetime.now(UTC)

        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    UPDATE opportunities
                    SET state = %s, attempt_history = %s::jsonb, outcome_evidence = %s::jsonb, updated_at = %s
                    WHERE client_id = %s AND id = %s::uuid
                    RETURNING *
                    """,
                    (next_state, json.dumps(attempts), json.dumps(next_outcome), now, client_id, opportunity_id),
                )
                r = cur.fetchone()
                conn.commit()
                return self._row_to_opp(r) if r else None
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    UPDATE opportunities
                    SET state = ?, attempt_history_json = ?, outcome_evidence_json = ?, updated_at = ?
                    WHERE client_id = ? AND id = ?
                    """,
                    (next_state, json.dumps(attempts), json.dumps(next_outcome), now.isoformat(), client_id, opportunity_id),
                )
                conn.commit()
                r = conn.execute("SELECT * FROM opportunities WHERE id = ?", (opportunity_id,)).fetchone()
                return self._row_to_opp(r, is_sqlite=True) if r else None
        opp.state = next_state
        opp.attempt_history = attempts
        opp.outcome_evidence = next_outcome
        opp.updated_at = now
        return opp

    def create_workflow_run(
        self,
        *,
        client_id: str,
        workflow_type: str,
        definition_version: str,
        opportunity_id: str | None,
        idempotency_key: str,
        input_payload: dict[str, Any],
        action_tier: int,
        approval_required: bool,
        scheduled_for: datetime | None = None,
        timeout_seconds: int = 300,
        max_attempts: int = 3,
        concurrency_key: str = "",
        reason: str = "",
    ) -> tuple[WorkflowRunRecord, bool]:
        wid = str(uuid4())
        now = datetime.now(UTC)
        sched = scheduled_for or now
        initial_state = "awaiting_approval" if approval_required else "scheduled"
        history = [{"at": now.isoformat(), "state": initial_state, "reason": reason or "created"}]

        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    INSERT INTO workflow_runs (
                        id, client_id, workflow_type, definition_version, opportunity_id,
                        idempotency_key, input_payload, state, action_tier, approval_required,
                        scheduled_for, timeout_seconds, attempt_count, max_attempts,
                        concurrency_key, last_error, compensation_state, audit_history, created_at, updated_at
                    ) VALUES (
                        %s::uuid, %s, %s, %s, %s::uuid,
                        %s, %s::jsonb, %s, %s, %s,
                        %s, %s, 0, %s,
                        %s, '', 'none', %s::jsonb, %s, %s
                    )
                    ON CONFLICT (idempotency_key) DO NOTHING
                    RETURNING *
                    """,
                    (
                        wid,
                        client_id,
                        workflow_type,
                        definition_version,
                        opportunity_id,
                        idempotency_key,
                        json.dumps(input_payload),
                        initial_state,
                        action_tier,
                        approval_required,
                        sched,
                        timeout_seconds,
                        max_attempts,
                        concurrency_key,
                        json.dumps(history),
                        now,
                        now,
                    ),
                )
                r = cur.fetchone()
                if r:
                    conn.commit()
                    return self._row_to_wf(r), True
                cur.execute("SELECT * FROM workflow_runs WHERE idempotency_key = %s", (idempotency_key,))
                existing = cur.fetchone()
                conn.commit()
                return self._row_to_wf(existing), False

        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                existing = conn.execute(
                    "SELECT * FROM workflow_runs WHERE idempotency_key = ?", (idempotency_key,)
                ).fetchone()
                if existing:
                    return self._row_to_wf(existing, is_sqlite=True), False
                conn.execute(
                    """
                    INSERT INTO workflow_runs (
                        id, client_id, workflow_type, definition_version, opportunity_id,
                        idempotency_key, input_payload_json, state, action_tier, approval_required,
                        scheduled_for, timeout_seconds, attempt_count, max_attempts,
                        concurrency_key, last_error, compensation_state, audit_history_json, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, '', 'none', ?, ?, ?)
                    """,
                    (
                        wid,
                        client_id,
                        workflow_type,
                        definition_version,
                        opportunity_id,
                        idempotency_key,
                        json.dumps(input_payload),
                        initial_state,
                        action_tier,
                        int(approval_required),
                        sched.isoformat(),
                        timeout_seconds,
                        max_attempts,
                        concurrency_key,
                        json.dumps(history),
                        now.isoformat(),
                        now.isoformat(),
                    ),
                )
                conn.commit()
                r = conn.execute("SELECT * FROM workflow_runs WHERE id = ?", (wid,)).fetchone()
                return self._row_to_wf(r, is_sqlite=True), True

        for rec in self._workflows.values():
            if rec.idempotency_key == idempotency_key:
                return rec, False
        rec = WorkflowRunRecord(
            id=wid,
            client_id=client_id,
            workflow_type=workflow_type,
            definition_version=definition_version,
            opportunity_id=opportunity_id,
            idempotency_key=idempotency_key,
            input_payload=input_payload,
            state=initial_state,
            action_tier=action_tier,
            approval_required=approval_required,
            scheduled_for=sched,
            timeout_seconds=timeout_seconds,
            max_attempts=max_attempts,
            concurrency_key=concurrency_key,
            audit_history=history,
            created_at=now,
            updated_at=now,
        )
        self._workflows[wid] = rec
        return rec, True

    def get_workflow_run(self, client_id: str, workflow_id: str) -> WorkflowRunRecord | None:
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    "SELECT * FROM workflow_runs WHERE client_id = %s AND id = %s::uuid",
                    (client_id, workflow_id),
                )
                r = cur.fetchone()
                return self._row_to_wf(r) if r else None
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                r = conn.execute(
                    "SELECT * FROM workflow_runs WHERE client_id = ? AND id = ?",
                    (client_id, workflow_id),
                ).fetchone()
                return self._row_to_wf(r, is_sqlite=True) if r else None
        rec = self._workflows.get(workflow_id)
        return rec if rec and rec.client_id == client_id else None

    def list_workflow_runs(self, client_id: str, limit: int = 100) -> list[WorkflowRunRecord]:
        if self.is_postgres_enabled:
            with pg_pipeline(
                self._database_url, row_factory=dict_row, tenant_id=client_id
            ) as conn:
                q = conn.execute(
                    "SELECT * FROM workflow_runs WHERE client_id = %s ORDER BY created_at DESC LIMIT %s",
                    (client_id, limit),
                )
            return [self._row_to_wf(r) for r in q.fetchall()]
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                rows = conn.execute(
                    "SELECT * FROM workflow_runs WHERE client_id = ? ORDER BY created_at DESC LIMIT ?",
                    (client_id, limit),
                ).fetchall()
                return [self._row_to_wf(r, is_sqlite=True) for r in rows]
        items = [w for w in self._workflows.values() if w.client_id == client_id]
        return sorted(items, key=lambda w: w.created_at, reverse=True)[:limit]

    def transition_workflow(
        self,
        *,
        client_id: str,
        workflow_id: str,
        new_state: str,
        reason: str,
        approved_by_user_id: str | None = None,
        increment_attempt: bool = False,
        last_error: str | None = None,
        scheduled_for: datetime | None = None,
        compensation_state: str | None = None,
    ) -> WorkflowRunRecord | None:
        wf = self.get_workflow_run(client_id, workflow_id)
        if wf is None:
            return None
        now = datetime.now(UTC)
        attempts = wf.attempt_count + (1 if increment_attempt else 0)
        err = wf.last_error if last_error is None else last_error
        sched = scheduled_for or wf.scheduled_for
        comp = compensation_state or wf.compensation_state
        approver = approved_by_user_id or wf.approved_by_user_id
        approved_at = now if approved_by_user_id else wf.approved_at
        history = [
            *wf.audit_history,
            {"at": now.isoformat(), "from": wf.state, "to": new_state, "reason": reason},
        ]

        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    UPDATE workflow_runs
                    SET state = %s,
                        attempt_count = %s,
                        last_error = %s,
                        scheduled_for = %s,
                        compensation_state = %s,
                        approved_by_user_id = %s::uuid,
                        approved_at = %s,
                        audit_history = %s::jsonb,
                        updated_at = %s
                    WHERE client_id = %s AND id = %s::uuid
                    RETURNING *
                    """,
                    (
                        new_state,
                        attempts,
                        err,
                        sched,
                        comp,
                        approver,
                        approved_at,
                        json.dumps(history),
                        now,
                        client_id,
                        workflow_id,
                    ),
                )
                r = cur.fetchone()
                conn.commit()
                return self._row_to_wf(r) if r else None
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    UPDATE workflow_runs
                    SET state = ?, attempt_count = ?, last_error = ?, scheduled_for = ?,
                        compensation_state = ?, approved_by_user_id = ?, approved_at = ?,
                        audit_history_json = ?, updated_at = ?
                    WHERE client_id = ? AND id = ?
                    """,
                    (
                        new_state,
                        attempts,
                        err,
                        sched.isoformat(),
                        comp,
                        approver,
                        approved_at.isoformat() if approved_at else None,
                        json.dumps(history),
                        now.isoformat(),
                        client_id,
                        workflow_id,
                    ),
                )
                conn.commit()
                r = conn.execute("SELECT * FROM workflow_runs WHERE id = ?", (workflow_id,)).fetchone()
                return self._row_to_wf(r, is_sqlite=True) if r else None
        wf.state = new_state
        wf.attempt_count = attempts
        wf.last_error = err
        wf.scheduled_for = sched
        wf.compensation_state = comp
        wf.approved_by_user_id = approver
        wf.approved_at = approved_at
        wf.audit_history = history
        wf.updated_at = now
        return wf

    def claim_due_workflows(
        self,
        *,
        client_id: str | None = None,
        limit: int = 25,
        reference_now: datetime | None = None,
    ) -> list[WorkflowRunRecord]:
        """Atomically transition due `scheduled` workflow runs to `running` for execution."""
        now = reference_now or datetime.now(UTC)
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id or "*") as conn,
                conn.cursor() as cur,
            ):
                if client_id:
                    cur.execute(
                        """
                        WITH due AS (
                            SELECT id FROM workflow_runs
                            WHERE state = 'scheduled' AND scheduled_for <= %s AND client_id = %s
                            ORDER BY scheduled_for ASC
                            FOR UPDATE SKIP LOCKED
                            LIMIT %s
                        )
                        UPDATE workflow_runs w
                        SET state = 'running',
                            updated_at = %s
                        FROM due
                        WHERE w.id = due.id
                        RETURNING w.*
                        """,
                        (now, client_id, limit, now),
                    )
                else:
                    cur.execute(
                        """
                        WITH due AS (
                            SELECT id FROM workflow_runs
                            WHERE state = 'scheduled' AND scheduled_for <= %s
                            ORDER BY scheduled_for ASC
                            FOR UPDATE SKIP LOCKED
                            LIMIT %s
                        )
                        UPDATE workflow_runs w
                        SET state = 'running',
                            updated_at = %s
                        FROM due
                        WHERE w.id = due.id
                        RETURNING w.*
                        """,
                        (now, limit, now),
                    )
                rows = cur.fetchall()
                conn.commit()
                return [self._row_to_wf(r) for r in rows]

        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                if client_id:
                    rows = conn.execute(
                        "SELECT * FROM workflow_runs WHERE state = 'scheduled' AND scheduled_for <= ? AND client_id = ? ORDER BY scheduled_for ASC LIMIT ?",
                        (now.isoformat(), client_id, limit),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT * FROM workflow_runs WHERE state = 'scheduled' AND scheduled_for <= ? ORDER BY scheduled_for ASC LIMIT ?",
                        (now.isoformat(), limit),
                    ).fetchall()
                claimed: list[WorkflowRunRecord] = []
                for r in rows:
                    cur = conn.execute(
                        "UPDATE workflow_runs SET state = 'running', updated_at = ? WHERE id = ? AND state = 'scheduled'",
                        (now.isoformat(), r["id"]),
                    )
                    if cur.rowcount == 1:
                        updated = conn.execute("SELECT * FROM workflow_runs WHERE id = ?", (r["id"],)).fetchone()
                        claimed.append(self._row_to_wf(updated, is_sqlite=True))
                conn.commit()
                return claimed

        due = [
            w
            for w in self._workflows.values()
            if w.state == "scheduled"
            and w.scheduled_for <= now
            and (not client_id or w.client_id == client_id)
        ]
        due.sort(key=lambda w: w.scheduled_for)
        claimed = due[:limit]
        for w in claimed:
            w.state = "running"
            w.updated_at = now
        return claimed

    def record_outcome_evidence(
        self,
        *,
        client_id: str,
        opportunity_id: str | None,
        workflow_run_id: str | None,
        stage: str,
        evidence_source: str,
        confidence: str,
        attribution_key: str,
        verified_value_inr: float = 0.0,
        provenance: dict[str, Any] | None = None,
    ) -> tuple[OutcomeEvidenceRecord, bool]:
        """Record idempotent outcome evidence and advance opportunity only on confirming stages."""
        eid = str(uuid4())
        now = datetime.now(UTC)
        prov = provenance or {}

        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    INSERT INTO outcome_evidence (
                        id, client_id, opportunity_id, workflow_run_id, stage,
                        evidence_source, confidence, attribution_key, verified_value_inr,
                        provenance, dispute_status, recorded_at
                    ) VALUES (%s::uuid, %s, %s::uuid, %s::uuid, %s, %s, %s, %s, %s, %s::jsonb, 'none', %s)
                    ON CONFLICT (attribution_key) DO NOTHING
                    RETURNING *
                    """,
                    (
                        eid,
                        client_id,
                        opportunity_id,
                        workflow_run_id,
                        stage,
                        evidence_source,
                        confidence,
                        attribution_key,
                        verified_value_inr,
                        json.dumps(prov),
                        now,
                    ),
                )
                r = cur.fetchone()
                created = r is not None
                if not r:
                    cur.execute("SELECT * FROM outcome_evidence WHERE attribution_key = %s", (attribution_key,))
                    r = cur.fetchone()
                conn.commit()
                rec = self._row_to_outcome(r)
        elif self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                existing = conn.execute(
                    "SELECT * FROM outcome_evidence WHERE attribution_key = ?", (attribution_key,)
                ).fetchone()
                if existing:
                    rec = self._row_to_outcome(existing, is_sqlite=True)
                    created = False
                else:
                    conn.execute(
                        """
                        INSERT INTO outcome_evidence (
                            id, client_id, opportunity_id, workflow_run_id, stage,
                            evidence_source, confidence, attribution_key, verified_value_inr,
                            provenance_json, dispute_status, recorded_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'none', ?)
                        """,
                        (
                            eid,
                            client_id,
                            opportunity_id,
                            workflow_run_id,
                            stage,
                            evidence_source,
                            confidence,
                            attribution_key,
                            verified_value_inr,
                            json.dumps(prov),
                            now.isoformat(),
                        ),
                    )
                    conn.commit()
                    row = conn.execute("SELECT * FROM outcome_evidence WHERE id = ?", (eid,)).fetchone()
                    rec = self._row_to_outcome(row, is_sqlite=True)
                    created = True
        else:
            existing = next((o for o in self._outcomes.values() if o.attribution_key == attribution_key), None)
            if existing:
                rec = existing
                created = False
            else:
                rec = OutcomeEvidenceRecord(
                    id=eid,
                    client_id=client_id,
                    opportunity_id=opportunity_id,
                    workflow_run_id=workflow_run_id,
                    stage=stage,
                    evidence_source=evidence_source,
                    confidence=confidence,
                    attribution_key=attribution_key,
                    verified_value_inr=verified_value_inr,
                    provenance=prov,
                    recorded_at=now,
                )
                self._outcomes[eid] = rec
                created = True

        # Critical Phase 14/16 rule: notification delivery alone NEVER marks an opportunity recovered.
        if created and opportunity_id:
            if stage in RECOVERY_CONFIRMING_STAGES:
                self.update_opportunity(
                    client_id=client_id,
                    opportunity_id=opportunity_id,
                    state="recovered",
                    outcome_evidence={
                        "stage": stage,
                        "evidence_id": rec.id,
                        "source": evidence_source,
                        "confidence": confidence,
                        "verified_value_inr": verified_value_inr,
                    },
                )
            elif stage in {"provider_accepted", "action_delivered"}:
                self.update_opportunity(
                    client_id=client_id,
                    opportunity_id=opportunity_id,
                    state="awaiting_customer",
                    outcome_evidence={
                        "stage": stage,
                        "last_delivery_evidence_id": rec.id,
                    },
                )
        return rec, created

    def list_outcomes(self, client_id: str, limit: int = 200) -> list[OutcomeEvidenceRecord]:
        if self.is_postgres_enabled:
            with pg_pipeline(
                self._database_url, row_factory=dict_row, tenant_id=client_id
            ) as conn:
                q = conn.execute(
                    "SELECT * FROM outcome_evidence WHERE client_id = %s ORDER BY recorded_at DESC LIMIT %s",
                    (client_id, limit),
                )
            return [self._row_to_outcome(r) for r in q.fetchall()]
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                rows = conn.execute(
                    "SELECT * FROM outcome_evidence WHERE client_id = ? ORDER BY recorded_at DESC LIMIT ?",
                    (client_id, limit),
                ).fetchall()
                return [self._row_to_outcome(r, is_sqlite=True) for r in rows]
        items = [o for o in self._outcomes.values() if o.client_id == client_id]
        return sorted(items, key=lambda o: o.recorded_at, reverse=True)[:limit]

    def dispute_outcome(
        self,
        *,
        client_id: str,
        evidence_id: str,
        dispute_status: str,
        reason: str,
        corrected_value_inr: float | None = None,
    ) -> OutcomeEvidenceRecord | None:
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    "SELECT * FROM outcome_evidence WHERE client_id = %s AND id = %s::uuid",
                    (client_id, evidence_id),
                )
                row = cur.fetchone()
                if not row:
                    return None
                prov = dict(row["provenance"] or {})
                prov["dispute_reason"] = reason
                val = float(row["verified_value_inr"]) if corrected_value_inr is None else corrected_value_inr
                cur.execute(
                    """
                    UPDATE outcome_evidence
                    SET dispute_status = %s, verified_value_inr = %s, provenance = %s::jsonb
                    WHERE client_id = %s AND id = %s::uuid
                    RETURNING *
                    """,
                    (dispute_status, val, json.dumps(prov), client_id, evidence_id),
                )
                updated = cur.fetchone()
                conn.commit()
                return self._row_to_outcome(updated) if updated else None

        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                row = conn.execute(
                    "SELECT * FROM outcome_evidence WHERE client_id = ? AND id = ?",
                    (client_id, evidence_id),
                ).fetchone()
                if not row:
                    return None
                prov = json.loads(row["provenance_json"] or "{}")
                prov["dispute_reason"] = reason
                val = float(row["verified_value_inr"]) if corrected_value_inr is None else corrected_value_inr
                conn.execute(
                    "UPDATE outcome_evidence SET dispute_status = ?, verified_value_inr = ?, provenance_json = ? WHERE client_id = ? AND id = ?",
                    (dispute_status, val, json.dumps(prov), client_id, evidence_id),
                )
                conn.commit()
                updated = conn.execute("SELECT * FROM outcome_evidence WHERE id = ?", (evidence_id,)).fetchone()
                return self._row_to_outcome(updated, is_sqlite=True) if updated else None

        rec = self._outcomes.get(evidence_id)
        if rec is None or rec.client_id != client_id:
            return None
        rec.dispute_status = dispute_status
        rec.provenance["dispute_reason"] = reason
        if corrected_value_inr is not None:
            rec.verified_value_inr = corrected_value_inr
        return rec

    def expire_overdue_opportunities(self, client_id: str, now: datetime | None = None) -> int:
        ref = now or datetime.now(UTC)
        expired = 0
        for opp in self.list_opportunities(client_id, limit=500):
            if (
                opp.recovery_deadline is not None
                and opp.recovery_deadline < ref
                and opp.state not in {"recovered", "closed", "rejected", "expired"}
            ):
                self.update_opportunity(
                    client_id=client_id,
                    opportunity_id=opp.id,
                    state="expired",
                    attempt_entry={"event": "deadline_expired"},
                )
                expired += 1
        return expired

    def compute_conversion_funnel(self, client_id: str) -> dict[str, Any]:
        """Compute verified vs unverified commercial funnel counts for a tenant."""
        if self.is_postgres_enabled:
            with pg_pipeline(
                self._database_url, row_factory=dict_row, tenant_id=client_id
            ) as conn:
                q_opps = conn.execute(
                    "SELECT * FROM opportunities WHERE client_id = %s ORDER BY priority ASC, created_at DESC LIMIT 500",
                    (client_id,),
                )
                q_outcomes = conn.execute(
                    "SELECT * FROM outcome_evidence WHERE client_id = %s ORDER BY recorded_at DESC LIMIT 500",
                    (client_id,),
                )
            opps = [self._row_to_opp(r) for r in q_opps.fetchall()]
            outcomes = [
                o
                for o in (self._row_to_outcome(r) for r in q_outcomes.fetchall())
                if o.dispute_status != "disputed"
            ]
        else:
            opps = self.list_opportunities(client_id, limit=500)
            outcomes = [
                o for o in self.list_outcomes(client_id, limit=500) if o.dispute_status != "disputed"
            ]
        stage_counts: dict[str, int] = {}
        for o in outcomes:
            stage_counts[o.stage] = stage_counts.get(o.stage, 0) + 1
        verified_value = sum(
            o.verified_value_inr for o in outcomes if o.stage in RECOVERY_CONFIRMING_STAGES
        )
        return {
            "client_id": client_id,
            "opportunities_detected": len(opps),
            "opportunities_recovered": sum(1 for o in opps if o.state == "recovered"),
            "opportunities_awaiting_customer": sum(1 for o in opps if o.state == "awaiting_customer"),
            "opportunities_escalated": sum(1 for o in opps if o.state == "escalated"),
            "opportunities_expired": sum(1 for o in opps if o.state == "expired"),
            "potential_value_inr": round(sum(o.potential_value_inr for o in opps), 2),
            "verified_recovered_value_inr": round(verified_value, 2),
            "evidence_stages": stage_counts,
        }
