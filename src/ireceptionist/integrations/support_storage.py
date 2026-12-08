"""In-portal support ticketing storage supporting PostgreSQL, SQLite WAL, and memory."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from psycopg.rows import dict_row

from ireceptionist.integrations.pg_pool import pg_connection

TicketCategory = Literal["outage", "voice_tuning", "calendar_sync", "billing", "telephony", "other"]
TicketPriority = Literal["p1", "p2", "p3"]
TicketStatus = Literal["open", "in_progress", "waiting_on_client", "resolved"]

SLA_BY_PLAN: dict[str, dict[str, str]] = {
    "pilot": {
        "channels": "In-Portal Ticket + Email",
        "coverage": "Mon–Sat, 10 AM–7 PM IST",
        "p1_sla": "< 4 hours",
        "p2_sla": "< 24 hours",
    },
    "starter": {
        "channels": "In-Portal Ticket + Email",
        "coverage": "Mon–Sat, 10 AM–7 PM IST",
        "p1_sla": "< 4 hours",
        "p2_sla": "< 24 hours",
    },
    "growth": {
        "channels": "WhatsApp Support Group + In-Portal + Email",
        "coverage": "7 Days/Week, 9 AM–9 PM IST",
        "p1_sla": "< 1 hour",
        "p2_sla": "< 6 hours",
    },
    "enterprise": {
        "channels": "Dedicated Account Manager + Priority Phone + WhatsApp",
        "coverage": "24×7 P1 On-Call + 7-Day Business Desk",
        "p1_sla": "< 30 minutes",
        "p2_sla": "< 2 hours",
    },
}

_SQLITE_SUPPORT_DDL = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS support_tickets (
    id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    created_by_user_id TEXT,
    call_session_id TEXT,
    category TEXT NOT NULL,
    priority TEXT NOT NULL DEFAULT 'p2',
    subject TEXT NOT NULL,
    description TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL,
    resolved_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_support_tickets_client_created
    ON support_tickets (client_id, created_at DESC);
"""


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    dt = datetime.fromisoformat(str(value))
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


@dataclass
class SupportTicketRecord:
    id: str
    client_id: str
    category: TicketCategory
    priority: TicketPriority
    subject: str
    description: str
    status: TicketStatus = "open"
    created_by_user_id: str | None = None
    call_session_id: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    resolved_at: datetime | None = None


class SupportStorage:
    """Stores customer support tickets linked optionally to call sessions."""

    def __init__(self, database_url: str = "", sqlite_path: str = "") -> None:
        self._database_url = database_url.strip()
        self._sqlite_path = "" if self._database_url else sqlite_path.strip()
        self._tickets: list[SupportTicketRecord] = []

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
        conn.executescript(_SQLITE_SUPPORT_DDL)
        return conn

    @staticmethod
    def _row_to_ticket(r: Any, *, is_sqlite: bool = False) -> SupportTicketRecord:
        return SupportTicketRecord(
            id=r["id"] if is_sqlite else str(r["id"]),
            client_id=r["client_id"],
            created_by_user_id=(
                r["created_by_user_id"]
                if is_sqlite
                else (str(r["created_by_user_id"]) if r["created_by_user_id"] else None)
            ),
            call_session_id=(
                r["call_session_id"]
                if is_sqlite
                else (str(r["call_session_id"]) if r["call_session_id"] else None)
            ),
            category=r["category"],
            priority=r["priority"],
            subject=r["subject"],
            description=r["description"],
            status=r["status"],
            created_at=_parse_dt(r["created_at"]),
            resolved_at=_parse_dt(r["resolved_at"]) if r["resolved_at"] else None,
        )

    def create_ticket(
        self,
        *,
        client_id: str,
        category: TicketCategory,
        priority: TicketPriority,
        subject: str,
        description: str,
        created_by_user_id: str | None = None,
        call_session_id: str | None = None,
    ) -> SupportTicketRecord:
        tid = str(uuid4())
        now = datetime.now(UTC)
        clean_call = call_session_id.strip() if call_session_id else None
        if clean_call == "":
            clean_call = None

        if self.is_postgres_enabled:
            with (
                pg_connection(
                    self._database_url,
                    row_factory=dict_row,
                    tenant_id=client_id,
                ) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    INSERT INTO support_tickets (
                        id, client_id, created_by_user_id, call_session_id,
                        category, priority, subject, description, status, created_at
                    ) VALUES (%s::uuid, %s, %s, %s, %s, %s, %s, %s, 'open', %s)
                    RETURNING *
                    """,
                    (
                        tid,
                        client_id,
                        created_by_user_id,
                        clean_call,
                        category,
                        priority,
                        subject.strip(),
                        description.strip(),
                        now,
                    ),
                )
                r = cur.fetchone()
                conn.commit()
                return self._row_to_ticket(r)

        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO support_tickets (
                        id, client_id, created_by_user_id, call_session_id,
                        category, priority, subject, description, status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'open', ?)
                    """,
                    (
                        tid,
                        client_id,
                        created_by_user_id,
                        clean_call,
                        category,
                        priority,
                        subject.strip(),
                        description.strip(),
                        now.isoformat(),
                    ),
                )
                conn.commit()
                r = conn.execute("SELECT * FROM support_tickets WHERE id = ?", (tid,)).fetchone()
                return self._row_to_ticket(r, is_sqlite=True)

        rec = SupportTicketRecord(
            id=tid,
            client_id=client_id,
            created_by_user_id=created_by_user_id,
            call_session_id=clean_call,
            category=category,
            priority=priority,
            subject=subject.strip(),
            description=description.strip(),
            status="open",
            created_at=now,
        )
        self._tickets.append(rec)
        return rec

    def list_tickets(
        self, *, client_id: str | None = None, limit: int = 100
    ) -> list[SupportTicketRecord]:
        if self.is_postgres_enabled:
            with (
                pg_connection(
                    self._database_url,
                    row_factory=dict_row,
                    tenant_id=client_id, system=client_id is None,
                ) as conn,
                conn.cursor() as cur,
            ):
                if client_id:
                    cur.execute(
                        "SELECT * FROM support_tickets WHERE client_id = %s ORDER BY created_at DESC LIMIT %s",
                        (client_id, limit),
                    )
                else:
                    cur.execute("SELECT * FROM support_tickets ORDER BY created_at DESC LIMIT %s", (limit,))
                return [self._row_to_ticket(r) for r in cur.fetchall()]
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                if client_id:
                    rows = conn.execute(
                        "SELECT * FROM support_tickets WHERE client_id = ? ORDER BY created_at DESC LIMIT ?",
                        (client_id, limit),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT * FROM support_tickets ORDER BY created_at DESC LIMIT ?", (limit,)
                    ).fetchall()
                return [self._row_to_ticket(r, is_sqlite=True) for r in rows]
        items = [t for t in self._tickets if not client_id or t.client_id == client_id]
        return list(reversed(items[-limit:]))

    def update_ticket_status(
        self, ticket_id: str, status: TicketStatus
    ) -> SupportTicketRecord | None:
        resolved_at = datetime.now(UTC) if status == "resolved" else None
        if self.is_postgres_enabled:
            with (
                pg_connection(
                    self._database_url,
                    row_factory=dict_row,
                    system=True,
                ) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    UPDATE support_tickets
                    SET status = %s, resolved_at = %s
                    WHERE id = %s::uuid
                    RETURNING *
                    """,
                    (status, resolved_at, ticket_id),
                )
                r = cur.fetchone()
                conn.commit()
                return self._row_to_ticket(r) if r else None
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                cur = conn.execute(
                    "UPDATE support_tickets SET status = ?, resolved_at = ? WHERE id = ?",
                    (status, resolved_at.isoformat() if resolved_at else None, ticket_id),
                )
                conn.commit()
                if cur.rowcount == 0:
                    return None
                r = conn.execute("SELECT * FROM support_tickets WHERE id = ?", (ticket_id,)).fetchone()
                return self._row_to_ticket(r, is_sqlite=True) if r else None
        for t in self._tickets:
            if t.id == ticket_id:
                t.status = status
                t.resolved_at = resolved_at
                return t
        return None
