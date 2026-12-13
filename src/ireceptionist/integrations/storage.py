"""PostgreSQL / Supabase repository with SQLite and in-memory fallbacks."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from psycopg.rows import dict_row

from ireceptionist.integrations.calendar import CalendarService
from ireceptionist.integrations.pg_pool import pg_connection, pg_pipeline

QualificationStatus = Literal["qualified", "nurture", "unqualified"]

_SQLITE_SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS call_sessions (
    id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    room_name TEXT NOT NULL UNIQUE,
    caller_number TEXT NOT NULL DEFAULT '',
    called_did TEXT NOT NULL DEFAULT '',
    telephony_provider TEXT NOT NULL DEFAULT 'livekit_sip',
    status TEXT NOT NULL DEFAULT 'active',
    started_at TEXT NOT NULL,
    ended_at TEXT,
    metadata TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS call_transcripts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    call_session_id TEXT NOT NULL,
    speaker TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL,
    metadata TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS qualified_leads (
    id TEXT PRIMARY KEY,
    call_session_id TEXT,
    client_id TEXT NOT NULL,
    caller_name TEXT NOT NULL DEFAULT '',
    caller_phone TEXT NOT NULL,
    budget_min_inr INTEGER,
    budget_max_inr INTEGER,
    preferred_locations TEXT NOT NULL DEFAULT '[]',
    asset_category TEXT NOT NULL DEFAULT '',
    acquisition_timeline TEXT NOT NULL DEFAULT '',
    qualification_status TEXT NOT NULL,
    qualification_notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS site_visit_bookings (
    id TEXT PRIMARY KEY,
    lead_id TEXT,
    call_session_id TEXT,
    client_id TEXT NOT NULL,
    project_name TEXT NOT NULL,
    scheduled_start TEXT NOT NULL,
    scheduled_end TEXT NOT NULL,
    calendar_event_id TEXT NOT NULL DEFAULT '',
    confirmation_status TEXT NOT NULL DEFAULT 'confirmed',
    whatsapp_dispatched INTEGER NOT NULL DEFAULT 0,
    sms_dispatched INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
"""


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))


@dataclass
class CallSessionRecord:
    id: str
    client_id: str
    room_name: str
    caller_number: str
    called_did: str
    telephony_provider: str = "livekit_sip"
    status: str = "active"
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    ended_at: datetime | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class TranscriptEntry:
    call_session_id: str
    speaker: Literal["caller", "agent", "system", "tool"]
    content: str
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class LeadRecord:
    id: str
    client_id: str
    caller_name: str
    caller_phone: str
    budget_min_inr: int | None
    budget_max_inr: int | None
    preferred_locations: list[str]
    asset_category: str
    acquisition_timeline: str
    qualification_status: QualificationStatus
    qualification_notes: str = ""
    call_session_id: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class SiteVisitBookingRecord:
    id: str
    client_id: str
    project_name: str
    scheduled_start: datetime
    scheduled_end: datetime
    calendar_event_id: str
    lead_id: str | None = None
    call_session_id: str | None = None
    confirmation_status: str = "confirmed"
    whatsapp_dispatched: bool = False
    sms_dispatched: bool = False
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    pending_start: datetime | None = None
    pending_end: datetime | None = None

    def overlaps(self, start: datetime, end: datetime) -> bool:
        return (self.scheduled_start < end and self.scheduled_end > start) or (
            self.pending_start is not None and self.pending_end is not None
            and self.pending_start < end and self.pending_end > start
        )


@dataclass
class ReturningCallerProfile:
    """Resolved memory for a caller recognized by inbound phone number."""

    caller_name: str
    caller_phone: str
    last_lead_id: str | None = None
    preferred_locations: list[str] = field(default_factory=list)
    asset_category: str = ""
    budget_max_inr: int | None = None
    upcoming_booking: SiteVisitBookingRecord | None = None
    recent_bookings: list[SiteVisitBookingRecord] = field(default_factory=list)
    recent_calls: list[dict[str, Any]] = field(default_factory=list)
    preferred_language: str = ""


_PLACEHOLDER_VALUES = frozenset(
    {
        "",
        "not provided",
        "not shared",
        "unknown",
        "n/a",
        "na",
        "none",
        "null",
        "prospective buyer",
        "caller",
        "anonymous",
        "[redacted]",
    }
)


class BookingConflictError(ValueError):
    """Raised when an atomic booking reservation overlaps an existing active booking."""


def is_placeholder_value(value: str | None) -> bool:
    """Return True when a model-supplied name/phone is empty or a placeholder."""
    return (value or "").strip().lower() in _PLACEHOLDER_VALUES


class CallStorage:
    """Persists call sessions, transcripts, qualified leads, and site visit bookings."""

    def __init__(self, database_url: str = "", sqlite_path: str = "") -> None:
        self._database_url = database_url.strip()
        self._sqlite_path = "" if self._database_url else sqlite_path.strip()
        self._sessions: dict[str, CallSessionRecord] = {}
        self._transcripts: list[TranscriptEntry] = []
        self._leads: dict[str, LeadRecord] = {}
        self._bookings: dict[str, SiteVisitBookingRecord] = {}
        self._booking_lock = threading.Lock()

        if self._sqlite_path:
            Path(self._sqlite_path).parent.mkdir(parents=True, exist_ok=True)
            with self._sqlite_conn() as conn:
                conn.executescript(_SQLITE_SCHEMA)
                conn.execute("BEGIN IMMEDIATE")
                columns = {row[1] for row in conn.execute("PRAGMA table_info(site_visit_bookings)")}
                for name in ("pending_start", "pending_end"):
                    if name not in columns:
                        conn.execute(f"ALTER TABLE site_visit_bookings ADD COLUMN {name} TEXT")
                conn.commit()
                if "erased_at" not in {r[1] for r in conn.execute("PRAGMA table_info(call_sessions)")}:
                    conn.execute("ALTER TABLE call_sessions ADD COLUMN erased_at TEXT")
                    conn.execute("UPDATE call_sessions SET erased_at=CURRENT_TIMESTAMP WHERE caller_number='ERASED'")
                conn.commit()

    @property
    def is_postgres_enabled(self) -> bool:
        return bool(self._database_url)

    @property
    def is_sqlite_enabled(self) -> bool:
        return bool(self._sqlite_path)

    @property
    def backend_name(self) -> str:
        if self.is_postgres_enabled:
            return "postgresql"
        if self.is_sqlite_enabled:
            return "sqlite"
        return "memory"

    def _sqlite_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._sqlite_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def create_call_session(
        self,
        *,
        client_id: str,
        room_name: str,
        caller_number: str = "",
        called_did: str = "",
        telephony_provider: str = "livekit_sip",
        metadata: dict[str, Any] | None = None,
    ) -> CallSessionRecord:
        session_id = str(uuid4())
        now = datetime.now(UTC)
        meta = metadata or {}

        if self.is_postgres_enabled:
            with pg_connection(
                self._database_url,
                row_factory=dict_row,
                tenant_id=client_id,
            ) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO call_sessions (
                            id, client_id, room_name, caller_number, called_did,
                            telephony_provider, status, started_at, metadata
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, 'active', %s, %s::jsonb)
                        ON CONFLICT (room_name) DO UPDATE
                        SET caller_number = EXCLUDED.caller_number
                        RETURNING id::text AS id, started_at
                        """,
                        (
                            session_id,
                            client_id,
                            room_name,
                            caller_number,
                            called_did,
                            telephony_provider,
                            now,
                            json.dumps(meta),
                        ),
                    )
                    row = cur.fetchone()
                    if row:
                        session_id = row["id"]
                        now = row["started_at"]
                conn.commit()
        elif self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                existing = conn.execute(
                    "SELECT id, started_at FROM call_sessions WHERE room_name = ?",
                    (room_name,),
                ).fetchone()
                if existing:
                    session_id = existing["id"]
                    now = _parse_dt(existing["started_at"])
                    conn.execute(
                        "UPDATE call_sessions SET caller_number = ? WHERE id = ? AND erased_at IS NULL",
                        (caller_number, session_id),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO call_sessions (
                            id, client_id, room_name, caller_number, called_did,
                            telephony_provider, status, started_at, metadata
                        )
                        VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?)
                        """,
                        (
                            session_id,
                            client_id,
                            room_name,
                            caller_number,
                            called_did,
                            telephony_provider,
                            now.isoformat(),
                            json.dumps(meta),
                        ),
                    )
                conn.commit()

        record = CallSessionRecord(
            id=session_id,
            client_id=client_id,
            room_name=room_name,
            caller_number=caller_number,
            called_did=called_did,
            telephony_provider=telephony_provider,
            started_at=now,
            metadata=meta,
        )
        self._sessions[session_id] = record
        return record

    def get_call_session(self, call_session_id: str) -> CallSessionRecord | None:
        if self.is_postgres_enabled:
            with pg_connection(
                self._database_url,
                row_factory=dict_row,
                tenant_id="*",
                read_only=True,
            ) as conn, conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM call_sessions WHERE id = %s::uuid",
                    (call_session_id,),
                )
                r = cur.fetchone()
                return self._row_to_call_session(r) if r else None
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                r = conn.execute(
                    "SELECT * FROM call_sessions WHERE id = ?",
                    (call_session_id,),
                ).fetchone()
                if not r:
                    return None
                return CallSessionRecord(
                    id=r["id"],
                    client_id=r["client_id"],
                    room_name=r["room_name"],
                    caller_number=r["caller_number"],
                    called_did=r["called_did"],
                    telephony_provider=r["telephony_provider"],
                    status=r["status"],
                    started_at=_parse_dt(r["started_at"]),
                    ended_at=_parse_dt(r["ended_at"]) if r["ended_at"] else None,
                    metadata=json.loads(r["metadata"] or "{}"),
                )
        return self._sessions.get(call_session_id)

    def complete_call_session(
        self, call_session_id: str, status: str = "completed"
    ) -> int:
        now = datetime.now(UTC)
        duration_seconds = 0
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id="*") as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE call_sessions
                        SET status = %s,
                            ended_at = %s,
                            duration_seconds = GREATEST(
                                0,
                                EXTRACT(EPOCH FROM (%s - started_at))::INTEGER
                            )
                        WHERE id = %s::uuid
                        RETURNING COALESCE(duration_seconds, 0)
                        """,
                        (status, now, now, call_session_id),
                    )
                    row = cur.fetchone()
                    if row:
                        duration_seconds = int(row[0] or 0)
                conn.commit()
        elif self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                row = conn.execute(
                    "SELECT started_at FROM call_sessions WHERE id = ?",
                    (call_session_id,),
                ).fetchone()
                if row:
                    started_at = _parse_dt(row["started_at"])
                    duration_seconds = max(0, int((now - started_at).total_seconds()))
                conn.execute(
                    "UPDATE call_sessions SET status = ?, ended_at = ? WHERE id = ?",
                    (status, now.isoformat(), call_session_id),
                )
                conn.commit()

        if call_session_id in self._sessions:
            rec = self._sessions[call_session_id]
            rec.status = status
            rec.ended_at = now
            duration_seconds = max(duration_seconds, max(0, int((now - rec.started_at).total_seconds())))
        return duration_seconds

    def update_call_caller_number(
        self, call_session_id: str, caller_number: str
    ) -> None:
        clean = (caller_number or "").strip()
        if not call_session_id or not clean:
            return
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id="*") as conn:
                conn.execute(
                    "UPDATE call_sessions SET caller_number = %s WHERE id = %s::uuid AND caller_number <> 'ERASED'",
                    (clean, call_session_id),
                )
                conn.commit()
        elif self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    "UPDATE call_sessions SET caller_number = ? WHERE id = ? AND erased_at IS NULL",
                    (clean, call_session_id),
                )
                conn.commit()
        if call_session_id in self._sessions and self._sessions[call_session_id].caller_number != "ERASED":
            self._sessions[call_session_id].caller_number = clean

    def update_call_metadata(
        self, call_session_id: str, patch: dict[str, Any]
    ) -> None:
        if not call_session_id or not patch:
            return
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id="*") as conn:
                conn.execute(
                    "UPDATE call_sessions SET metadata = COALESCE(metadata, '{}'::jsonb) || %s::jsonb WHERE id = %s::uuid AND caller_number IS DISTINCT FROM 'ERASED'",
                    (json.dumps(patch), call_session_id),
                )
                conn.commit()
        elif self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                row = conn.execute(
                    "SELECT metadata FROM call_sessions WHERE id = ?",
                    (call_session_id,),
                ).fetchone()
                existing = json.loads(row["metadata"] or "{}") if row else {}
                existing.update(patch)
                conn.execute(
                    "UPDATE call_sessions SET metadata = ? WHERE id = ? AND caller_number IS NOT 'ERASED'",
                    (json.dumps(existing), call_session_id),
                )
                conn.commit()
        if call_session_id in self._sessions and self._sessions[call_session_id].caller_number != "ERASED":
            self._sessions[call_session_id].metadata.update(patch)

    def append_transcript(
        self,
        *,
        call_session_id: str,
        speaker: Literal["caller", "agent", "system", "tool"],
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> TranscriptEntry:
        now = datetime.now(UTC)
        meta = metadata or {}
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id="*") as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO call_transcripts (call_session_id, speaker, content, created_at, metadata)
                        VALUES (%s::uuid, %s, %s, %s, %s::jsonb)
                        """,
                        (call_session_id, speaker, content, now, json.dumps(meta)),
                    )
                conn.commit()
        elif self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO call_transcripts (call_session_id, speaker, content, created_at, metadata)
                    SELECT ?, ?, ?, ?, ? WHERE EXISTS (
                        SELECT 1 FROM call_sessions WHERE id = ? AND erased_at IS NULL
                    )
                    """,
                    (call_session_id, speaker, content, now.isoformat(), json.dumps(meta), call_session_id),
                )
                conn.commit()

        entry = TranscriptEntry(
            call_session_id=call_session_id,
            speaker=speaker,
            content=content,
            created_at=now,
            metadata=meta,
        )
        if not self.is_postgres_enabled and not self.is_sqlite_enabled:
            session = self._sessions.get(call_session_id)
            if session is None or session.caller_number != "ERASED":
                self._transcripts.append(entry)
        return entry

    def save_lead(
        self,
        *,
        client_id: str,
        caller_name: str,
        caller_phone: str,
        budget_min_inr: int | None,
        budget_max_inr: int | None,
        preferred_locations: list[str],
        asset_category: str,
        acquisition_timeline: str,
        qualification_status: QualificationStatus,
        qualification_notes: str = "",
        call_session_id: str | None = None,
    ) -> LeadRecord:
        lead_id = str(uuid4())
        now = datetime.now(UTC)

        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id=client_id) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO qualified_leads (
                            id, call_session_id, client_id, caller_name, caller_phone,
                            budget_min_inr, budget_max_inr, preferred_locations,
                            asset_category, acquisition_timeline, qualification_status,
                            qualification_notes, created_at, updated_at
                        )
                        VALUES (
                            %s::uuid, %s::uuid, %s, %s, %s,
                            %s, %s, %s,
                            %s, %s, %s,
                            %s, %s, %s
                        )
                        """,
                        (
                            lead_id,
                            call_session_id,
                            client_id,
                            caller_name,
                            caller_phone,
                            budget_min_inr,
                            budget_max_inr,
                            preferred_locations,
                            asset_category,
                            acquisition_timeline,
                            qualification_status,
                            qualification_notes,
                            now,
                            now,
                        ),
                    )
                    if cur.rowcount != 1:
                        raise ValueError("Call erased or unavailable")
                conn.commit()
        elif self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute("BEGIN IMMEDIATE")
                if call_session_id and conn.execute(
                    "SELECT 1 FROM call_sessions WHERE id=? AND erased_at IS NOT NULL",
                    (call_session_id,),
                ).fetchone():
                    raise ValueError("Call erased")
                conn.execute(
                    """
                    INSERT INTO qualified_leads (
                        id, call_session_id, client_id, caller_name, caller_phone,
                        budget_min_inr, budget_max_inr, preferred_locations,
                        asset_category, acquisition_timeline, qualification_status,
                        qualification_notes, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        lead_id,
                        call_session_id,
                        client_id,
                        caller_name,
                        caller_phone,
                        budget_min_inr,
                        budget_max_inr,
                        json.dumps(preferred_locations),
                        asset_category,
                        acquisition_timeline,
                        qualification_status,
                        qualification_notes,
                        now.isoformat(),
                        now.isoformat(),
                    ),
                )
                conn.commit()

        elif (
            call_session_id
            and (parent := self._sessions.get(call_session_id))
            and parent.caller_number == "ERASED"
        ):
            raise ValueError("Call erased")

        record = LeadRecord(
            id=lead_id,
            client_id=client_id,
            caller_name=caller_name,
            caller_phone=caller_phone,
            budget_min_inr=budget_min_inr,
            budget_max_inr=budget_max_inr,
            preferred_locations=preferred_locations,
            asset_category=asset_category,
            acquisition_timeline=acquisition_timeline,
            qualification_status=qualification_status,
            qualification_notes=qualification_notes,
            call_session_id=call_session_id,
            created_at=now,
        )
        self._leads[lead_id] = record
        return record

    def reserve_booking(
        self,
        *,
        client_id: str,
        project_name: str,
        scheduled_start: datetime,
        scheduled_end: datetime,
        calendar_event_id: str = "",
        lead_id: str | None = None,
        call_session_id: str | None = None,
        confirmation_status: str = "synchronization_pending",
        whatsapp_dispatched: bool = False,
        sms_dispatched: bool = False,
        booking_id: str | None = None,
    ) -> SiteVisitBookingRecord:
        """Atomically check slot overlap and persist a booking reservation."""
        booking_id = booking_id or str(uuid4())
        now = datetime.now(UTC)

        if self.is_postgres_enabled:
            with pg_connection(
                self._database_url,
                row_factory=dict_row,
                tenant_id=client_id,
            ) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT pg_advisory_xact_lock(hashtext('booking:' || %s))",
                        (client_id,),
                    )
                    cur.execute(
                        """
                        SELECT 1 FROM site_visit_bookings
                        WHERE client_id = %s
                          AND confirmation_status <> 'cancelled'
                          AND ((scheduled_start < %s AND scheduled_end > %s)
                               OR (pending_start < %s AND pending_end > %s))
                        LIMIT 1
                        """,
                        (client_id, scheduled_end, scheduled_start, scheduled_end, scheduled_start),
                    )
                    if cur.fetchone() is not None:
                        raise BookingConflictError(
                            "Requested slot is already booked for this agency."
                        )
                    cur.execute(
                        """
                        INSERT INTO site_visit_bookings (
                            id, lead_id, call_session_id, client_id, project_name,
                            scheduled_start, scheduled_end, calendar_event_id,
                            confirmation_status, whatsapp_dispatched, sms_dispatched, created_at
                        )
                        VALUES (%s::uuid, %s::uuid, %s::uuid, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        RETURNING *
                        """,
                        (
                            booking_id,
                            lead_id,
                            call_session_id,
                            client_id,
                            project_name,
                            scheduled_start,
                            scheduled_end,
                            calendar_event_id,
                            confirmation_status,
                            whatsapp_dispatched,
                            sms_dispatched,
                            now,
                        ),
                    )
                    row = cur.fetchone()
                conn.commit()
                return self._row_to_booking(row)

        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute("BEGIN IMMEDIATE")
                existing_rows = conn.execute(
                    """
                    SELECT scheduled_start, scheduled_end, pending_start, pending_end FROM site_visit_bookings
                    WHERE client_id = ? AND confirmation_status != 'cancelled'
                    """,
                    (client_id,),
                ).fetchall()
                for row in existing_rows:
                    b_start = _parse_dt(row["scheduled_start"])
                    b_end = _parse_dt(row["scheduled_end"])
                    if (b_start < scheduled_end and b_end > scheduled_start) or (
                        row["pending_start"] and _parse_dt(row["pending_start"]) < scheduled_end
                        and _parse_dt(row["pending_end"]) > scheduled_start
                    ):
                        conn.rollback()
                        raise BookingConflictError(
                            "Requested slot is already booked for this agency."
                        )
                conn.execute(
                    """
                    INSERT INTO site_visit_bookings (
                        id, lead_id, call_session_id, client_id, project_name,
                        scheduled_start, scheduled_end, calendar_event_id,
                        confirmation_status, whatsapp_dispatched, sms_dispatched, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        booking_id,
                        lead_id,
                        call_session_id,
                        client_id,
                        project_name,
                        scheduled_start.isoformat(),
                        scheduled_end.isoformat(),
                        calendar_event_id,
                        confirmation_status,
                        int(whatsapp_dispatched),
                        int(sms_dispatched),
                        now.isoformat(),
                    ),
                )
                conn.commit()
        else:
            with self._booking_lock:
                for existing in self._bookings.values():
                    if (
                        existing.client_id == client_id
                        and existing.confirmation_status != "cancelled"
                        and existing.overlaps(scheduled_start, scheduled_end)
                    ):
                        raise BookingConflictError(
                            "Requested slot is already booked for this agency."
                        )
                record = SiteVisitBookingRecord(
                    id=booking_id,
                    client_id=client_id,
                    project_name=project_name,
                    scheduled_start=scheduled_start,
                    scheduled_end=scheduled_end,
                    calendar_event_id=calendar_event_id,
                    lead_id=lead_id,
                    call_session_id=call_session_id,
                    confirmation_status=confirmation_status,
                    whatsapp_dispatched=whatsapp_dispatched,
                    sms_dispatched=sms_dispatched,
                    created_at=now,
                )
                self._bookings[booking_id] = record
                return record

        record = SiteVisitBookingRecord(
            id=booking_id,
            client_id=client_id,
            project_name=project_name,
            scheduled_start=scheduled_start,
            scheduled_end=scheduled_end,
            calendar_event_id=calendar_event_id,
            lead_id=lead_id,
            call_session_id=call_session_id,
            confirmation_status=confirmation_status,
            whatsapp_dispatched=whatsapp_dispatched,
            sms_dispatched=sms_dispatched,
            created_at=now,
        )
        self._bookings[booking_id] = record
        return record

    def update_booking_details(
        self,
        booking_id: str,
        *,
        calendar_event_id: str | None = None,
        confirmation_status: str | None = None,
        whatsapp_dispatched: bool | None = None,
        sms_dispatched: bool | None = None,
    ) -> SiteVisitBookingRecord | None:
        if self.is_postgres_enabled:
            with (
                pg_connection(
                    self._database_url,
                    row_factory=dict_row,
                    tenant_id="*",
                ) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    UPDATE site_visit_bookings
                    SET calendar_event_id = COALESCE(%s, calendar_event_id),
                        confirmation_status = COALESCE(%s, confirmation_status),
                        whatsapp_dispatched = COALESCE(%s, whatsapp_dispatched),
                        sms_dispatched = COALESCE(%s, sms_dispatched)
                    WHERE id = %s::uuid
                    RETURNING *
                    """,
                    (
                        calendar_event_id,
                        confirmation_status,
                        whatsapp_dispatched,
                        sms_dispatched,
                        booking_id,
                    ),
                )
                r = cur.fetchone()
                conn.commit()
                return self._row_to_booking(r) if r else None
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                existing = conn.execute(
                    "SELECT * FROM site_visit_bookings WHERE id = ?", (booking_id,)
                ).fetchone()
                if not existing:
                    return None
                conn.execute(
                    """
                    UPDATE site_visit_bookings
                    SET calendar_event_id = ?,
                        confirmation_status = ?,
                        whatsapp_dispatched = ?,
                        sms_dispatched = ?
                    WHERE id = ?
                    """,
                    (
                        existing["calendar_event_id"] if calendar_event_id is None else calendar_event_id,
                        existing["confirmation_status"] if confirmation_status is None else confirmation_status,
                        existing["whatsapp_dispatched"] if whatsapp_dispatched is None else int(whatsapp_dispatched),
                        existing["sms_dispatched"] if sms_dispatched is None else int(sms_dispatched),
                        booking_id,
                    ),
                )
                conn.commit()
                r = conn.execute(
                    "SELECT * FROM site_visit_bookings WHERE id = ?", (booking_id,)
                ).fetchone()
                return self._row_to_booking(r, is_sqlite=True) if r else None
        rec = self._bookings.get(booking_id)
        if rec is None:
            return None
        if calendar_event_id is not None:
            rec.calendar_event_id = calendar_event_id
        if confirmation_status is not None:
            rec.confirmation_status = confirmation_status
        if whatsapp_dispatched is not None:
            rec.whatsapp_dispatched = whatsapp_dispatched
        if sms_dispatched is not None:
            rec.sms_dispatched = sms_dispatched
        return rec

    def save_booking(
        self,
        *,
        client_id: str,
        project_name: str,
        scheduled_start: datetime,
        scheduled_end: datetime,
        calendar_event_id: str,
        lead_id: str | None = None,
        call_session_id: str | None = None,
        whatsapp_dispatched: bool = False,
        sms_dispatched: bool = False,
        booking_id: str | None = None,
    ) -> SiteVisitBookingRecord:
        booking_id = booking_id or str(uuid4())
        now = datetime.now(UTC)

        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id=client_id) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO site_visit_bookings (
                            id, lead_id, call_session_id, client_id, project_name,
                            scheduled_start, scheduled_end, calendar_event_id,
                            confirmation_status, whatsapp_dispatched, sms_dispatched, created_at
                        )
                        VALUES (%s::uuid, %s::uuid, %s::uuid, %s, %s, %s, %s, %s, 'confirmed', %s, %s, %s)
                        """,
                        (
                            booking_id,
                            lead_id,
                            call_session_id,
                            client_id,
                            project_name,
                            scheduled_start,
                            scheduled_end,
                            calendar_event_id,
                            whatsapp_dispatched,
                            sms_dispatched,
                            now,
                        ),
                    )
                conn.commit()
        elif self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO site_visit_bookings (
                        id, lead_id, call_session_id, client_id, project_name,
                        scheduled_start, scheduled_end, calendar_event_id,
                        confirmation_status, whatsapp_dispatched, sms_dispatched, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'confirmed', ?, ?, ?)
                    """,
                    (
                        booking_id,
                        lead_id,
                        call_session_id,
                        client_id,
                        project_name,
                        scheduled_start.isoformat(),
                        scheduled_end.isoformat(),
                        calendar_event_id,
                        int(whatsapp_dispatched),
                        int(sms_dispatched),
                        now.isoformat(),
                    ),
                )
                conn.commit()

        record = SiteVisitBookingRecord(
            id=booking_id,
            client_id=client_id,
            project_name=project_name,
            scheduled_start=scheduled_start,
            scheduled_end=scheduled_end,
            calendar_event_id=calendar_event_id,
            lead_id=lead_id,
            call_session_id=call_session_id,
            whatsapp_dispatched=whatsapp_dispatched,
            sms_dispatched=sms_dispatched,
            created_at=now,
        )
        self._bookings[booking_id] = record
        return record

    @staticmethod
    def _row_to_call_session(r: Any, *, is_sqlite: bool = False) -> CallSessionRecord:
        return CallSessionRecord(
            id=r["id"] if is_sqlite else str(r["id"]),
            client_id=r["client_id"],
            room_name=r["room_name"],
            caller_number=r["caller_number"],
            called_did=r["called_did"],
            telephony_provider=r["telephony_provider"],
            status=r["status"],
            started_at=_parse_dt(r["started_at"]) if is_sqlite else r["started_at"],
            ended_at=(
                (_parse_dt(r["ended_at"]) if r["ended_at"] else None)
                if is_sqlite
                else r["ended_at"]
            ),
            metadata=json.loads(r["metadata"] or "{}") if is_sqlite else (r["metadata"] or {}),
        )

    @staticmethod
    def _row_to_lead(r: Any, *, is_sqlite: bool = False) -> LeadRecord:
        return LeadRecord(
            id=r["id"] if is_sqlite else str(r["id"]),
            client_id=r["client_id"],
            caller_name=r["caller_name"],
            caller_phone=r["caller_phone"],
            budget_min_inr=r["budget_min_inr"],
            budget_max_inr=r["budget_max_inr"],
            preferred_locations=(
                json.loads(r["preferred_locations"] or "[]")
                if is_sqlite
                else list(r["preferred_locations"] or [])
            ),
            asset_category=r["asset_category"],
            acquisition_timeline=r["acquisition_timeline"],
            qualification_status=r["qualification_status"],
            qualification_notes=r["qualification_notes"],
            call_session_id=(
                r["call_session_id"]
                if is_sqlite
                else (str(r["call_session_id"]) if r["call_session_id"] else None)
            ),
            created_at=_parse_dt(r["created_at"]) if is_sqlite else r["created_at"],
        )

    def list_dashboard_records(
        self, client_id: str | None = None, *, limit: int | None = 100
    ) -> tuple[list[CallSessionRecord], list[LeadRecord], list[SiteVisitBookingRecord]]:
        """Fetch calls, leads, and bookings in a single pipelined DB round-trip."""
        eff_limit = max(1, int(limit)) if limit is not None else 1_000_000_000
        if self.is_postgres_enabled:
            with pg_pipeline(
                self._database_url,
                row_factory=dict_row,
                tenant_id=client_id or "*",
            ) as conn:
                if client_id:
                    q_calls = conn.execute(
                        "SELECT * FROM call_sessions WHERE client_id = %s ORDER BY started_at DESC LIMIT %s",
                        (client_id, eff_limit),
                    )
                    q_leads = conn.execute(
                        "SELECT * FROM qualified_leads WHERE client_id = %s ORDER BY created_at DESC LIMIT %s",
                        (client_id, eff_limit),
                    )
                    q_bookings = conn.execute(
                        "SELECT * FROM site_visit_bookings WHERE client_id = %s ORDER BY scheduled_start ASC LIMIT %s",
                        (client_id, eff_limit),
                    )
                else:
                    q_calls = conn.execute(
                        "SELECT * FROM call_sessions ORDER BY started_at DESC LIMIT %s",
                        (eff_limit,),
                    )
                    q_leads = conn.execute(
                        "SELECT * FROM qualified_leads ORDER BY created_at DESC LIMIT %s",
                        (eff_limit,),
                    )
                    q_bookings = conn.execute(
                        "SELECT * FROM site_visit_bookings ORDER BY scheduled_start ASC LIMIT %s",
                        (eff_limit,),
                    )
            return (
                [self._row_to_call_session(r) for r in q_calls.fetchall()],
                [self._row_to_lead(r) for r in q_leads.fetchall()],
                [self._row_to_booking(r) for r in q_bookings.fetchall()],
            )
        return (
            self.list_call_sessions(client_id=client_id, limit=limit),
            self.list_leads(client_id=client_id, limit=limit),
            self.list_bookings(client_id=client_id, limit=limit),
        )

    def get_overview_counts(self) -> dict[str, int]:
        """Return aggregate call/lead/booking counts in a single DB round-trip."""
        if self.is_postgres_enabled:
            with pg_connection(
                self._database_url,
                row_factory=dict_row,
                tenant_id="*",
                read_only=True,
            ) as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT
                        (SELECT COUNT(*) FROM call_sessions) AS calls,
                        (SELECT COUNT(*) FROM call_sessions WHERE status = 'active') AS active_calls,
                        (SELECT COUNT(*) FROM qualified_leads) AS leads,
                        (SELECT COUNT(*) FROM qualified_leads WHERE qualification_status = 'qualified') AS qualified_leads,
                        (SELECT COUNT(*) FROM site_visit_bookings) AS bookings,
                        (SELECT COUNT(*) FROM site_visit_bookings WHERE confirmation_status = 'confirmed') AS confirmed_bookings
                    """
                )
                r = cur.fetchone() or {}
                return {k: int(r.get(k) or 0) for k in (
                    "calls",
                    "active_calls",
                    "leads",
                    "qualified_leads",
                    "bookings",
                    "confirmed_bookings",
                )}
        calls = self.list_call_sessions()
        leads = self.list_leads()
        bookings = self.list_bookings()
        return {
            "calls": len(calls),
            "active_calls": sum(1 for c in calls if c.status == "active"),
            "leads": len(leads),
            "qualified_leads": sum(1 for ld in leads if ld.qualification_status == "qualified"),
            "bookings": len(bookings),
            "confirmed_bookings": sum(1 for b in bookings if b.confirmation_status == "confirmed"),
        }

    def list_call_sessions(
        self, client_id: str | None = None, *, limit: int | None = 100, offset: int = 0
    ) -> list[CallSessionRecord]:
        offset = max(0, offset)
        eff_limit = max(1, int(limit)) if limit is not None else 1_000_000_000
        if self.is_postgres_enabled:
            with pg_pipeline(
                self._database_url,
                row_factory=dict_row,
                tenant_id=client_id or "*",
            ) as conn:
                if client_id:
                    q = conn.execute(
                        "SELECT * FROM call_sessions WHERE client_id = %s ORDER BY started_at DESC, id DESC LIMIT %s OFFSET %s",
                        (client_id, eff_limit, offset),
                    )
                else:
                    q = conn.execute(
                        "SELECT * FROM call_sessions ORDER BY started_at DESC, id DESC LIMIT %s OFFSET %s",
                        (eff_limit, offset),
                    )
            return [self._row_to_call_session(r) for r in q.fetchall()]
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                if client_id:
                    rows = conn.execute(
                        "SELECT * FROM call_sessions WHERE client_id = ? ORDER BY started_at DESC, id DESC LIMIT ? OFFSET ?",
                        (client_id, eff_limit, offset),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT * FROM call_sessions ORDER BY started_at DESC, id DESC LIMIT ? OFFSET ?",
                        (eff_limit, offset),
                    ).fetchall()
                return [
                    CallSessionRecord(
                        id=r["id"],
                        client_id=r["client_id"],
                        room_name=r["room_name"],
                        caller_number=r["caller_number"],
                        called_did=r["called_did"],
                        telephony_provider=r["telephony_provider"],
                        status=r["status"],
                        started_at=_parse_dt(r["started_at"]),
                        ended_at=_parse_dt(r["ended_at"]) if r["ended_at"] else None,
                        metadata=json.loads(r["metadata"] or "{}"),
                    )
                    for r in rows
                ]

        sessions = list(self._sessions.values())
        if client_id:
            sessions = [s for s in sessions if s.client_id == client_id]
        sessions.sort(key=lambda item: (item.started_at, item.id), reverse=True)
        return sessions[offset : offset + eff_limit]

    def get_lead(self, lead_id: str) -> LeadRecord | None:
        if self.is_postgres_enabled:
            try:
                from uuid import UUID

                UUID(lead_id)
            except ValueError:
                return None
            with (
                pg_connection(
                    self._database_url,
                    row_factory=dict_row,
                    tenant_id="*",
                    read_only=True,
                ) as conn,
                conn.cursor() as cur,
            ):
                cur.execute("SELECT * FROM qualified_leads WHERE id = %s::uuid", (lead_id,))
                r = cur.fetchone()
                return self._row_to_lead(r) if r else None
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                r = conn.execute("SELECT * FROM qualified_leads WHERE id = ?", (lead_id,)).fetchone()
                return self._row_to_lead(r, is_sqlite=True) if r else None
        return self._leads.get(lead_id)

    def list_leads(self, client_id: str | None = None, *, limit: int | None = 100) -> list[LeadRecord]:
        eff_limit = max(1, int(limit)) if limit is not None else 1_000_000_000
        if self.is_postgres_enabled:
            with pg_pipeline(
                self._database_url,
                row_factory=dict_row,
                tenant_id=client_id or "*",
            ) as conn:
                if client_id:
                    q = conn.execute(
                        "SELECT * FROM qualified_leads WHERE client_id = %s ORDER BY created_at DESC LIMIT %s",
                        (client_id, eff_limit),
                    )
                else:
                    q = conn.execute(
                        "SELECT * FROM qualified_leads ORDER BY created_at DESC LIMIT %s",
                        (eff_limit,),
                    )
            return [self._row_to_lead(r) for r in q.fetchall()]
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                if client_id:
                    rows = conn.execute(
                        "SELECT * FROM qualified_leads WHERE client_id = ? ORDER BY created_at DESC LIMIT ?",
                        (client_id, eff_limit),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT * FROM qualified_leads ORDER BY created_at DESC LIMIT ?",
                        (eff_limit,),
                    ).fetchall()
                return [
                    LeadRecord(
                        id=r["id"],
                        client_id=r["client_id"],
                        caller_name=r["caller_name"],
                        caller_phone=r["caller_phone"],
                        budget_min_inr=r["budget_min_inr"],
                        budget_max_inr=r["budget_max_inr"],
                        preferred_locations=json.loads(r["preferred_locations"] or "[]"),
                        asset_category=r["asset_category"],
                        acquisition_timeline=r["acquisition_timeline"],
                        qualification_status=r["qualification_status"],
                        qualification_notes=r["qualification_notes"],
                        call_session_id=r["call_session_id"],
                        created_at=_parse_dt(r["created_at"]),
                    )
                    for r in rows
                ]

        leads = list(self._leads.values())
        if client_id:
            leads = [lead for lead in leads if lead.client_id == client_id]
        return sorted(leads, key=lambda item: item.created_at, reverse=True)

    def list_bookings(
        self, client_id: str | None = None, *, limit: int | None = 100
    ) -> list[SiteVisitBookingRecord]:
        eff_limit = max(1, int(limit)) if limit is not None else 1_000_000_000
        if self.is_postgres_enabled:
            with pg_pipeline(
                self._database_url,
                row_factory=dict_row,
                tenant_id=client_id or "*",
            ) as conn:
                if client_id:
                    q = conn.execute(
                        "SELECT * FROM site_visit_bookings WHERE client_id = %s ORDER BY scheduled_start ASC LIMIT %s",
                        (client_id, eff_limit),
                    )
                else:
                    q = conn.execute(
                        "SELECT * FROM site_visit_bookings ORDER BY scheduled_start ASC LIMIT %s",
                        (eff_limit,),
                    )
            return [self._row_to_booking(r) for r in q.fetchall()]
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                if client_id:
                    rows = conn.execute(
                        "SELECT * FROM site_visit_bookings WHERE client_id = ? ORDER BY scheduled_start ASC LIMIT ?",
                        (client_id, eff_limit),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT * FROM site_visit_bookings ORDER BY scheduled_start ASC LIMIT ?",
                        (eff_limit,),
                    ).fetchall()
                return [self._row_to_booking(row, is_sqlite=True) for row in rows]

        bookings = list(self._bookings.values())
        if client_id:
            bookings = [
                booking for booking in bookings if booking.client_id == client_id
            ]
        return sorted(bookings, key=lambda item: item.scheduled_start)

    def get_transcript(self, call_session_id: str) -> list[TranscriptEntry]:
        if self.is_postgres_enabled:
            with pg_connection(
                self._database_url,
                row_factory=dict_row,
                tenant_id="*",
                read_only=True,
            ) as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT call_session_id::text, speaker, content, created_at, metadata
                    FROM call_transcripts
                    WHERE call_session_id = %s::uuid
                    ORDER BY id ASC
                    """,
                    (call_session_id,),
                )
                return [
                    TranscriptEntry(
                        call_session_id=r["call_session_id"],
                        speaker=r["speaker"],
                        content=r["content"],
                        created_at=r["created_at"],
                        metadata=r["metadata"] or {},
                    )
                    for r in cur.fetchall()
                ]
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                rows = conn.execute(
                    """
                    SELECT call_session_id, speaker, content, created_at, metadata
                    FROM call_transcripts
                    WHERE call_session_id = ?
                    ORDER BY id ASC
                    """,
                    (call_session_id,),
                ).fetchall()
                return [
                    TranscriptEntry(
                        call_session_id=r["call_session_id"],
                        speaker=r["speaker"],
                        content=r["content"],
                        created_at=_parse_dt(r["created_at"]),
                        metadata=json.loads(r["metadata"] or "{}"),
                    )
                    for r in rows
                ]
        return [t for t in self._transcripts if t.call_session_id == call_session_id]

    @staticmethod
    def _row_to_booking(r: Any, *, is_sqlite: bool = False) -> SiteVisitBookingRecord:
        return SiteVisitBookingRecord(
            id=r["id"] if is_sqlite else str(r["id"]),
            client_id=r["client_id"],
            project_name=r["project_name"],
            scheduled_start=_parse_dt(r["scheduled_start"]) if is_sqlite else r["scheduled_start"],
            scheduled_end=_parse_dt(r["scheduled_end"]) if is_sqlite else r["scheduled_end"],
            calendar_event_id=r["calendar_event_id"],
            pending_start=_parse_dt(r["pending_start"]) if r["pending_start"] else None,
            pending_end=_parse_dt(r["pending_end"]) if r["pending_end"] else None,
            lead_id=r["lead_id"] if is_sqlite else (str(r["lead_id"]) if r["lead_id"] else None),
            call_session_id=(
                r["call_session_id"]
                if is_sqlite
                else (str(r["call_session_id"]) if r["call_session_id"] else None)
            ),
            confirmation_status=r["confirmation_status"],
            whatsapp_dispatched=bool(r["whatsapp_dispatched"]) if is_sqlite else r["whatsapp_dispatched"],
            sms_dispatched=bool(r["sms_dispatched"]) if is_sqlite else r["sms_dispatched"],
            created_at=_parse_dt(r["created_at"]) if is_sqlite else r["created_at"],
        )

    def get_booking(self, booking_id: str) -> SiteVisitBookingRecord | None:
        if self.is_postgres_enabled:
            with pg_connection(
                self._database_url,
                row_factory=dict_row,
                tenant_id="*",
                read_only=True,
            ) as conn, conn.cursor() as cur:
                cur.execute("SELECT * FROM site_visit_bookings WHERE id = %s::uuid", (booking_id,))
                r = cur.fetchone()
                return self._row_to_booking(r) if r else None
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                r = conn.execute(
                    "SELECT * FROM site_visit_bookings WHERE id = ?", (booking_id,)
                ).fetchone()
                return self._row_to_booking(r, is_sqlite=True) if r else None
        return self._bookings.get(booking_id)

    def update_booking_status(
        self, booking_id: str, confirmation_status: str
    ) -> SiteVisitBookingRecord | None:
        if self.is_postgres_enabled:
            with (
                pg_connection(
                    self._database_url,
                    row_factory=dict_row,
                    tenant_id="*",
                ) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    "UPDATE site_visit_bookings SET confirmation_status = %s WHERE id = %s::uuid RETURNING *",
                    (confirmation_status, booking_id),
                )
                r = cur.fetchone()
                conn.commit()
                return self._row_to_booking(r) if r else None
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                cur = conn.execute(
                    "UPDATE site_visit_bookings SET confirmation_status = ? WHERE id = ?",
                    (confirmation_status, booking_id),
                )
                conn.commit()
                if cur.rowcount == 0:
                    return None
                r = conn.execute(
                    "SELECT * FROM site_visit_bookings WHERE id = ?", (booking_id,)
                ).fetchone()
                return self._row_to_booking(r, is_sqlite=True) if r else None
        if booking_id in self._bookings:
            self._bookings[booking_id].confirmation_status = confirmation_status
            return self._bookings[booking_id]
        return None

    def _hold_move(self, booking_id: str, start: datetime, end: datetime) -> tuple[SiteVisitBookingRecord, bool]:
        """Serialize with reserve_booking. Only the first requester can patch Google."""
        def check(record: SiteVisitBookingRecord) -> bool:
            if record.confirmation_status == "cancelled":
                raise BookingConflictError("Booking has been cancelled.")
            if record.pending_start is None:
                return True
            if (record.pending_start, record.pending_end) != (start, end):
                raise BookingConflictError("Another calendar change is pending.")
            return False

        conflict = "Requested reschedule slot is already booked."
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, row_factory=dict_row, tenant_id="*") as conn:
                row = conn.execute(
                    "SELECT client_id FROM site_visit_bookings WHERE id = %s::uuid", (booking_id,)
                ).fetchone()
                if not row:
                    raise BookingConflictError("Booking unavailable.")
                client = row["client_id"]
                conn.execute("SELECT pg_advisory_xact_lock(hashtext('booking:' || %s))", (client,))
                row = conn.execute(
                    "SELECT * FROM site_visit_bookings WHERE id = %s::uuid FOR UPDATE", (booking_id,)
                ).fetchone()
                if not row:
                    raise BookingConflictError("Booking unavailable.")
                record = self._row_to_booking(row)
                if not check(record):
                    return record, False
                if conn.execute(
                    """SELECT 1 FROM site_visit_bookings
                       WHERE client_id = %s AND id <> %s::uuid AND confirmation_status <> 'cancelled'
                         AND ((scheduled_start < %s AND scheduled_end > %s)
                           OR (pending_start < %s AND pending_end > %s)) LIMIT 1""",
                    (client, booking_id, end, start, end, start),
                ).fetchone():
                    raise BookingConflictError(conflict)
                conn.execute(
                    "UPDATE site_visit_bookings SET pending_start=%s, pending_end=%s WHERE id=%s::uuid",
                    (start, end, booking_id),
                )
                conn.commit()
                return record, True
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute("SELECT * FROM site_visit_bookings WHERE id=?", (booking_id,)).fetchone()
                if not row:
                    raise BookingConflictError("Booking unavailable.")
                record = self._row_to_booking(row, is_sqlite=True)
                if not check(record):
                    return record, False
                others = conn.execute(
                    """SELECT * FROM site_visit_bookings WHERE client_id=? AND id!=?
                       AND confirmation_status!='cancelled'""", (record.client_id, booking_id),
                )
                if any(self._row_to_booking(r, is_sqlite=True).overlaps(start, end) for r in others):
                    raise BookingConflictError(conflict)
                conn.execute(
                    "UPDATE site_visit_bookings SET pending_start=?, pending_end=? WHERE id=?",
                    (start.isoformat(), end.isoformat(), booking_id),
                )
                conn.commit()
                return record, True
        with self._booking_lock:
            if booking_id not in self._bookings:
                raise BookingConflictError("Booking unavailable.")
            record = self._bookings[booking_id]
            if not check(record):
                return record, False
            for other in self._bookings.values():
                if (other.id != booking_id and other.client_id == record.client_id
                        and other.confirmation_status != "cancelled" and other.overlaps(start, end)):
                    raise BookingConflictError(conflict)
            record.pending_start, record.pending_end = start, end
            return record, True

    def _finish_move(self, booking_id: str, start: datetime, end: datetime, status: str | None) -> None:
        # A definite rejection clears only the hold. A stale response cannot resurrect a cancellation.
        sql = """UPDATE site_visit_bookings SET
                 scheduled_start=CASE WHEN %s THEN pending_start ELSE scheduled_start END,
                 scheduled_end=CASE WHEN %s THEN pending_end ELSE scheduled_end END,
                 confirmation_status=COALESCE(%s, confirmation_status),
                 pending_start=NULL, pending_end=NULL
                 WHERE id=%s AND pending_start=%s AND pending_end=%s AND confirmation_status!='cancelled'"""
        args = (status is not None, status is not None, status, booking_id)
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id="*") as conn:
                conn.execute(sql, (*args, start, end))
                conn.commit()
        elif self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(sql.replace("%s", "?"), (*args, start.isoformat(), end.isoformat()))
                conn.commit()
        else:
            with self._booking_lock:
                record = self._bookings.get(booking_id)
                if (record and record.confirmation_status != "cancelled"
                        and (record.pending_start, record.pending_end) == (start, end)):
                    if status is not None:
                        record.scheduled_start, record.scheduled_end = start, end
                        record.confirmation_status = status
                    record.pending_start = record.pending_end = None

    def reschedule_booking(
        self,
        booking_id: str,
        scheduled_start: datetime,
        scheduled_end: datetime,
        confirmation_status: str = "rescheduled",
        *,
        calendar: CalendarService | None = None,
        calendar_id: str | None = None,
    ) -> SiteVisitBookingRecord | None:
        if not self.get_booking(booking_id):
            return None
        start, end = scheduled_start, scheduled_end
        record, owner = self._hold_move(booking_id, start, end)
        if not owner:
            start, end = record.pending_start, record.pending_end
        if calendar and record.calendar_event_id:
            event = {"event_id": record.calendar_event_id, "calendar_id": calendar_id}
            applied = False
            if owner:
                try:
                    calendar.reschedule_event(
                        **event, new_start=start, duration_minutes=int((end - start).total_seconds() // 60)
                    )
                    applied = True
                except ValueError as exc:
                    self._finish_move(booking_id, start, end, None)
                    raise BookingConflictError(str(exc)) from exc
                except Exception:  # noqa: BLE001 - check provider state before retrying
                    applied = False
            if not applied:
                try:
                    applied = calendar.event_times(**event) == (start, end)
                except Exception as exc:
                    raise BookingConflictError("Calendar change pending reconciliation.") from exc
                if not applied:
                    raise BookingConflictError("Calendar change pending reconciliation.")
        self._finish_move(booking_id, start, end, confirmation_status)
        updated = self.get_booking(booking_id)
        if not updated or updated.confirmation_status == "cancelled" or (
            updated.scheduled_start, updated.scheduled_end
        ) != (start, end):
            raise BookingConflictError("Calendar change could not be verified.")
        return updated

    def update_lead_status(
        self,
        lead_id: str,
        qualification_status: QualificationStatus,
        notes: str | None = None,
    ) -> LeadRecord | None:
        now = datetime.now(UTC)
        if self.is_postgres_enabled:
            with (
                pg_connection(
                    self._database_url,
                    row_factory=dict_row,
                    tenant_id="*",
                ) as conn,
                conn.cursor() as cur,
            ):
                if notes is not None:
                    cur.execute(
                        """
                        UPDATE qualified_leads
                        SET qualification_status = %s, qualification_notes = %s, updated_at = %s
                        WHERE id = %s::uuid AND caller_phone <> 'ERASED' RETURNING *
                        """,
                        (qualification_status, notes, now, lead_id),
                    )
                else:
                    cur.execute(
                        """
                        UPDATE qualified_leads
                        SET qualification_status = %s, updated_at = %s
                        WHERE id = %s::uuid AND caller_phone <> 'ERASED' RETURNING *
                        """,
                        (qualification_status, now, lead_id),
                    )
                r = cur.fetchone()
                conn.commit()
                if not r:
                    return None
                return LeadRecord(
                    id=str(r["id"]),
                    client_id=r["client_id"],
                    caller_name=r["caller_name"],
                    caller_phone=r["caller_phone"],
                    budget_min_inr=r["budget_min_inr"],
                    budget_max_inr=r["budget_max_inr"],
                    preferred_locations=list(r["preferred_locations"] or []),
                    asset_category=r["asset_category"],
                    acquisition_timeline=r["acquisition_timeline"],
                    qualification_status=r["qualification_status"],
                    qualification_notes=r["qualification_notes"],
                    call_session_id=str(r["call_session_id"])
                    if r["call_session_id"]
                    else None,
                    created_at=r["created_at"],
                )
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                if notes is not None:
                    cur = conn.execute(
                        "UPDATE qualified_leads SET qualification_status = ?, qualification_notes = ?, updated_at = ? WHERE id = ? AND caller_phone <> 'ERASED'",
                        (qualification_status, notes, now.isoformat(), lead_id),
                    )
                else:
                    cur = conn.execute(
                        "UPDATE qualified_leads SET qualification_status = ?, updated_at = ? WHERE id = ? AND caller_phone <> 'ERASED'",
                        (qualification_status, now.isoformat(), lead_id),
                    )
                conn.commit()
                if cur.rowcount == 0:
                    return None
                r = conn.execute(
                    "SELECT * FROM qualified_leads WHERE id = ?", (lead_id,)
                ).fetchone()
                if not r:
                    return None
                return LeadRecord(
                    id=r["id"],
                    client_id=r["client_id"],
                    caller_name=r["caller_name"],
                    caller_phone=r["caller_phone"],
                    budget_min_inr=r["budget_min_inr"],
                    budget_max_inr=r["budget_max_inr"],
                    preferred_locations=json.loads(r["preferred_locations"] or "[]"),
                    asset_category=r["asset_category"],
                    acquisition_timeline=r["acquisition_timeline"],
                    qualification_status=r["qualification_status"],
                    qualification_notes=r["qualification_notes"],
                    call_session_id=r["call_session_id"],
                    created_at=_parse_dt(r["created_at"]),
                )
        if lead_id in self._leads and self._leads[lead_id].caller_phone != "ERASED":
            self._leads[lead_id].qualification_status = qualification_status
            if notes is not None:
                self._leads[lead_id].qualification_notes = notes
            return self._leads[lead_id]
        return None

    @staticmethod
    def _phone_matches(stored: str, target: str) -> bool:
        a = re.sub(r"\D+", "", stored)
        b = re.sub(r"\D+", "", target)
        if not a or not b:
            return False
        if a == b:
            return True
        return len(a) >= 10 and len(b) >= 10 and a[-10:] == b[-10:]

    def get_caller_history(
        self,
        client_id: str,
        phone: str,
        *,
        limit_calls: int = 3,
        limit_bookings: int = 5,
        exclude_call_session_id: str | None = None,
    ) -> dict[str, Any]:
        """Return matching leads, bookings, and concise recent call log summaries for one caller."""
        if is_placeholder_value(phone):
            return {"leads": [], "bookings": [], "calls": []}

        all_calls, all_leads, all_bookings = self.list_dashboard_records(
            client_id=client_id, limit=None
        )
        matching_sessions = [
            s
            for s in all_calls
            if self._phone_matches(s.caller_number, phone)
            and (not exclude_call_session_id or s.id != exclude_call_session_id)
        ]
        matching_session_ids = {s.id for s in matching_sessions}

        matching_leads = [
            lead
            for lead in all_leads
            if self._phone_matches(lead.caller_phone, phone)
            or (lead.call_session_id and lead.call_session_id in matching_session_ids)
        ]
        lead_ids = {ld.id for ld in matching_leads}

        matching_bookings = [
            bk
            for bk in sorted(all_bookings, key=lambda item: item.scheduled_start, reverse=True)
            if bk.lead_id in lead_ids
            or (bk.call_session_id and bk.call_session_id in matching_session_ids)
        ][:limit_bookings]

        recent_calls: list[dict[str, Any]] = []
        for sess in sorted(matching_sessions, key=lambda item: item.started_at, reverse=True)[:limit_calls]:
            summary = str((sess.metadata or {}).get("call_summary") or "").strip()
            if not summary:
                entries = self.get_transcript(sess.id)
                snippets = [
                    f"{'Caller' if e.speaker == 'caller' else 'Agent'}: {e.content[:120]}"
                    for e in entries
                    if e.speaker in {"caller", "agent"} and e.content.strip()
                ]
                summary = " | ".join(snippets[:4])
            recent_calls.append(
                {
                    "call_session_id": sess.id,
                    "started_at": sess.started_at.isoformat(),
                    "status": sess.status,
                    "direction": str((sess.metadata or {}).get("direction") or "inbound"),
                    "preferred_language": str((sess.metadata or {}).get("preferred_language") or ""),
                    "summary": summary[:400],
                }
            )

        return {
            "leads": matching_leads,
            "bookings": matching_bookings,
            "calls": recent_calls,
        }

    def find_returning_caller(
        self, client_id: str, phone: str
    ) -> ReturningCallerProfile | None:
        """Look up saved caller name, bookings, and call history for an inbound phone number."""
        history = self.get_caller_history(client_id, phone, limit_calls=3, limit_bookings=5)
        matching_leads: list[LeadRecord] = history["leads"]
        matching_bookings: list[SiteVisitBookingRecord] = history["bookings"]
        recent_calls: list[dict[str, Any]] = history["calls"]

        if not matching_leads and not matching_bookings and not recent_calls:
            return None

        named_lead = next(
            (ld for ld in matching_leads if not is_placeholder_value(ld.caller_name)),
            None,
        )
        latest_lead = matching_leads[0] if matching_leads else None
        now_utc = datetime.now(UTC)
        upcoming_booking = next(
            (
                bk
                for bk in sorted(matching_bookings, key=lambda item: item.scheduled_start)
                if bk.confirmation_status != "cancelled" and bk.scheduled_start >= now_utc
            ),
            None,
        )

        preferred_lang = next(
            (str(c.get("preferred_language") or "") for c in recent_calls if c.get("preferred_language")),
            "",
        )

        return ReturningCallerProfile(
            caller_name=named_lead.caller_name.strip() if named_lead else "",
            caller_phone=phone.strip(),
            last_lead_id=latest_lead.id if latest_lead else None,
            preferred_locations=list(latest_lead.preferred_locations or []) if latest_lead else [],
            asset_category=(latest_lead.asset_category or "") if latest_lead else "",
            budget_max_inr=latest_lead.budget_max_inr if latest_lead else None,
            upcoming_booking=upcoming_booking,
            recent_bookings=matching_bookings,
            recent_calls=recent_calls,
            preferred_language=preferred_lang,
        )

    def export_caller_data(self, client_id: str, phone: str) -> dict[str, Any]:
        """Export all stored call sessions, leads, bookings, and transcripts for one caller phone."""
        all_calls, all_leads, all_bookings = self.list_dashboard_records(
            client_id=client_id, limit=None
        )
        matching_calls = [
            c
            for c in all_calls
            if self._phone_matches(c.caller_number, phone)
        ]
        matching_leads = [
            lead
            for lead in all_leads
            if self._phone_matches(lead.caller_phone, phone)
        ]
        lead_ids = {lead.id for lead in matching_leads}
        call_ids = {c.id for c in matching_calls}
        matching_bookings = [
            bk
            for bk in all_bookings
            if bk.lead_id in lead_ids or bk.call_session_id in call_ids
        ]
        transcripts: dict[str, list[dict[str, Any]]] = {}
        for c in matching_calls:
            transcripts[c.id] = [
                {
                    "speaker": t.speaker,
                    "content": t.content,
                    "created_at": t.created_at.isoformat(),
                }
                for t in self.get_transcript(c.id)
            ]
        return {
            "client_id": client_id,
            "query_phone": phone,
            "calls": [
                {
                    "id": c.id,
                    "caller_number": c.caller_number,
                    "started_at": c.started_at.isoformat(),
                    "status": c.status,
                }
                for c in matching_calls
            ],
            "leads": [
                {
                    "id": ld.id,
                    "caller_name": ld.caller_name,
                    "caller_phone": ld.caller_phone,
                    "qualification_status": ld.qualification_status,
                    "qualification_notes": ld.qualification_notes,
                }
                for ld in matching_leads
            ],
            "bookings": [
                {
                    "id": bk.id,
                    "project_name": bk.project_name,
                    "scheduled_start": bk.scheduled_start.isoformat(),
                    "confirmation_status": bk.confirmation_status,
                }
                for bk in matching_bookings
            ],
            "transcripts": transcripts,
        }

    def erase_caller_pii(self, client_id: str, phone: str) -> dict[str, int]:
        """Anonymize caller PII across calls, transcripts, and leads per DPDP request."""
        exported = self.export_caller_data(client_id, phone)
        call_ids = [c["id"] for c in exported["calls"]]
        lead_ids = [ld["id"] for ld in exported["leads"]]
        now = datetime.now(UTC)
        redacted_transcripts = 0

        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, tenant_id=client_id) as conn,
                conn.cursor() as cur,
            ):
                for cid in call_ids:
                    cur.execute(
                        "UPDATE call_sessions SET caller_number = 'ERASED', metadata = metadata - 'discovery' - 'call_summary' - 'summary_source' WHERE id = %s::uuid",
                        (cid,),
                    )
                    cur.execute(
                        "UPDATE call_transcripts SET content = '[Redacted per DPDP request]', metadata = '{}' WHERE call_session_id = %s::uuid",
                        (cid,),
                    )
                    redacted_transcripts += cur.rowcount or 0
                for lid in lead_ids:
                    cur.execute(
                        """
                        UPDATE qualified_leads
                        SET caller_name = '[Erased per DPDP]',
                            caller_phone = 'ERASED',
                            qualification_notes = '[Erased per DPDP]',
                            updated_at = %s
                        WHERE id = %s::uuid
                        """,
                        (now, lid),
                    )
                conn.commit()
        elif self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                for cid in call_ids:
                    conn.execute(
                        "UPDATE call_sessions SET caller_number = 'ERASED', erased_at = CURRENT_TIMESTAMP, metadata = CASE WHEN json_extract(metadata, '$.direction') IN ('inbound','outbound') THEN json_object('direction',json_extract(metadata,'$.direction')) ELSE '{}' END WHERE id = ?",
                        (cid,),
                    )
                    cur = conn.execute(
                        "UPDATE call_transcripts SET content = '[Redacted per DPDP request]', metadata = '{}' WHERE call_session_id = ?",
                        (cid,),
                    )
                    redacted_transcripts += cur.rowcount or 0
                for lid in lead_ids:
                    conn.execute(
                        """
                        UPDATE qualified_leads
                        SET caller_name = '[Erased per DPDP]',
                            caller_phone = 'ERASED',
                            qualification_notes = '[Erased per DPDP]',
                            updated_at = ?
                        WHERE id = ?
                        """,
                        (now.isoformat(), lid),
                    )
                conn.commit()
        else:
            call_set = set(call_ids)
            lead_set = set(lead_ids)
            for cid in call_set:
                if cid in self._sessions:
                    self._sessions[cid].caller_number = "ERASED"
                    metadata = self._sessions[cid].metadata
                    direction = metadata.get("direction")
                    metadata.clear()
                    if direction in ("inbound", "outbound"):
                        metadata["direction"] = direction
            for entry in self._transcripts:
                if entry.call_session_id in call_set:
                    entry.content = "[Redacted per DPDP request]"
                    entry.metadata.clear()
                    redacted_transcripts += 1
            for lid in lead_set:
                if lid in self._leads:
                    self._leads[lid].caller_name = "[Erased per DPDP]"
                    self._leads[lid].caller_phone = "ERASED"
                    self._leads[lid].qualification_notes = "[Erased per DPDP]"

        return {
            "calls_anonymized": len(call_ids),
            "leads_anonymized": len(lead_ids),
            "transcripts_redacted": redacted_transcripts,
        }

    def update_lead_details(
        self,
        lead_id: str,
        *,
        caller_name: str | None = None,
        caller_phone: str | None = None,
        budget_min_inr: int | None = None,
        budget_max_inr: int | None = None,
        preferred_locations: list[str] | None = None,
        asset_category: str | None = None,
        acquisition_timeline: str | None = None,
        qualification_status: QualificationStatus | None = None,
        qualification_notes: str | None = None,
    ) -> LeadRecord | None:
        now = datetime.now(UTC)
        existing = self.get_lead(lead_id)
        if existing is None or existing.caller_phone == "ERASED":
            return None
        new_name = caller_name.strip() if caller_name is not None else existing.caller_name
        new_phone = caller_phone.strip() if caller_phone is not None else existing.caller_phone
        new_bmin = budget_min_inr if budget_min_inr is not None else existing.budget_min_inr
        new_bmax = budget_max_inr if budget_max_inr is not None else existing.budget_max_inr
        new_locs = preferred_locations if preferred_locations is not None else existing.preferred_locations
        new_cat = asset_category.strip() if asset_category is not None else existing.asset_category
        new_tl = acquisition_timeline.strip() if acquisition_timeline is not None else existing.acquisition_timeline
        new_status = qualification_status if qualification_status is not None else existing.qualification_status
        new_notes = qualification_notes if qualification_notes is not None else existing.qualification_notes

        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=existing.client_id) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    UPDATE qualified_leads
                    SET caller_name = %s,
                        caller_phone = %s,
                        budget_min_inr = %s,
                        budget_max_inr = %s,
                        preferred_locations = %s::text[],
                        asset_category = %s,
                        acquisition_timeline = %s,
                        qualification_status = %s,
                        qualification_notes = %s,
                        updated_at = %s
                    WHERE id = %s::uuid AND caller_phone <> 'ERASED'
                    RETURNING *
                    """,
                    (
                        new_name,
                        new_phone,
                        new_bmin,
                        new_bmax,
                        new_locs,
                        new_cat,
                        new_tl,
                        new_status,
                        new_notes,
                        now,
                        lead_id,
                    ),
                )
                r = cur.fetchone()
                conn.commit()
                if not r:
                    return None
                return LeadRecord(
                    id=str(r["id"]),
                    client_id=r["client_id"],
                    caller_name=r["caller_name"],
                    caller_phone=r["caller_phone"],
                    budget_min_inr=r["budget_min_inr"],
                    budget_max_inr=r["budget_max_inr"],
                    preferred_locations=list(r["preferred_locations"] or []),
                    asset_category=r["asset_category"],
                    acquisition_timeline=r["acquisition_timeline"],
                    qualification_status=r["qualification_status"],
                    qualification_notes=r["qualification_notes"],
                    call_session_id=str(r["call_session_id"]) if r["call_session_id"] else None,
                    created_at=r["created_at"],
                )
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    UPDATE qualified_leads
                    SET caller_name = ?, caller_phone = ?, budget_min_inr = ?, budget_max_inr = ?,
                        preferred_locations = ?, asset_category = ?, acquisition_timeline = ?,
                        qualification_status = ?, qualification_notes = ?, updated_at = ?
                    WHERE id = ? AND caller_phone <> 'ERASED'
                    """,
                    (
                        new_name,
                        new_phone,
                        new_bmin,
                        new_bmax,
                        json.dumps(new_locs),
                        new_cat,
                        new_tl,
                        new_status,
                        new_notes,
                        now.isoformat(),
                        lead_id,
                    ),
                )
                conn.commit()
            return next((x for x in self.list_leads(client_id=existing.client_id) if x.id == lead_id), None)

        rec = self._leads.get(lead_id)
        if rec is None:
            return None
        rec.caller_name = new_name
        rec.caller_phone = new_phone
        rec.budget_min_inr = new_bmin
        rec.budget_max_inr = new_bmax
        rec.preferred_locations = list(new_locs)
        rec.asset_category = new_cat
        rec.acquisition_timeline = new_tl
        rec.qualification_status = new_status
        rec.qualification_notes = new_notes
        return rec

    def delete_lead(self, lead_id: str) -> bool:
        existing = self.get_lead(lead_id)
        if existing is None:
            return False
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id=existing.client_id) as conn, conn.cursor() as cur:
                cur.execute(
                    "UPDATE site_visit_bookings SET lead_id = NULL WHERE lead_id = %s::uuid",
                    (lead_id,),
                )
                cur.execute("DELETE FROM qualified_leads WHERE id = %s::uuid", (lead_id,))
                deleted = (cur.rowcount or 0) > 0
                conn.commit()
                return deleted
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute("UPDATE site_visit_bookings SET lead_id = NULL WHERE lead_id = ?", (lead_id,))
                cur = conn.execute("DELETE FROM qualified_leads WHERE id = ?", (lead_id,))
                conn.commit()
                return cur.rowcount > 0
        for b in self._bookings.values():
            if b.lead_id == lead_id:
                b.lead_id = None
        return self._leads.pop(lead_id, None) is not None

    def update_booking_fields(
        self,
        booking_id: str,
        *,
        project_name: str | None = None,
        confirmation_status: str | None = None,
    ) -> SiteVisitBookingRecord | None:
        existing = self.get_booking(booking_id)
        if existing is None:
            return None
        new_proj = project_name.strip() if project_name is not None else existing.project_name
        new_status = confirmation_status if confirmation_status is not None else existing.confirmation_status
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=existing.client_id) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    UPDATE site_visit_bookings
                    SET project_name = %s, confirmation_status = %s
                    WHERE id = %s::uuid RETURNING *
                    """,
                    (new_proj, new_status, booking_id),
                )
                r = cur.fetchone()
                conn.commit()
                return self._row_to_booking(r) if r else None
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    "UPDATE site_visit_bookings SET project_name = ?, confirmation_status = ? WHERE id = ?",
                    (new_proj, new_status, booking_id),
                )
                conn.commit()
            return self.get_booking(booking_id)
        existing.project_name = new_proj
        existing.confirmation_status = new_status
        return existing

    def delete_booking(self, booking_id: str) -> bool:
        existing = self.get_booking(booking_id)
        if existing is None:
            return False
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id=existing.client_id) as conn, conn.cursor() as cur:
                cur.execute("DELETE FROM site_visit_bookings WHERE id = %s::uuid", (booking_id,))
                deleted = (cur.rowcount or 0) > 0
                conn.commit()
                return deleted
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                cur = conn.execute("DELETE FROM site_visit_bookings WHERE id = ?", (booking_id,))
                conn.commit()
                return cur.rowcount > 0
        return self._bookings.pop(booking_id, None) is not None

    def delete_call_session(self, call_session_id: str) -> bool:
        existing = self.get_call_session(call_session_id)
        if existing is None:
            return False
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id=existing.client_id) as conn, conn.cursor() as cur:
                cur.execute(
                    "UPDATE site_visit_bookings SET call_session_id = NULL WHERE call_session_id = %s::uuid",
                    (call_session_id,),
                )
                cur.execute(
                    "UPDATE qualified_leads SET call_session_id = NULL WHERE call_session_id = %s::uuid",
                    (call_session_id,),
                )
                cur.execute(
                    "DELETE FROM call_transcripts WHERE call_session_id = %s::uuid",
                    (call_session_id,),
                )
                cur.execute("DELETE FROM call_sessions WHERE id = %s::uuid", (call_session_id,))
                deleted = (cur.rowcount or 0) > 0
                conn.commit()
                return deleted
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    "UPDATE site_visit_bookings SET call_session_id = NULL WHERE call_session_id = ?",
                    (call_session_id,),
                )
                conn.execute(
                    "UPDATE qualified_leads SET call_session_id = NULL WHERE call_session_id = ?",
                    (call_session_id,),
                )
                conn.execute("DELETE FROM call_transcripts WHERE call_session_id = ?", (call_session_id,))
                cur = conn.execute("DELETE FROM call_sessions WHERE id = ?", (call_session_id,))
                conn.commit()
                return cur.rowcount > 0
        self._transcripts = [t for t in self._transcripts if t.call_session_id != call_session_id]
        for b in self._bookings.values():
            if b.call_session_id == call_session_id:
                b.call_session_id = None
        for ld in self._leads.values():
            if ld.call_session_id == call_session_id:
                ld.call_session_id = None
        return self._sessions.pop(call_session_id, None) is not None
