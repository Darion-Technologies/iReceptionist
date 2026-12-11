"""PostgreSQL and SQLite storage for multi-tenant telephony DID pool and branch routing."""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, ClassVar, Literal
from uuid import UUID, uuid4

from psycopg.rows import dict_row

from ireceptionist.integrations.pg_pool import pg_connection
from ireceptionist.integrations.sqlite_helpers import open_sqlite

TelephonyProvider = Literal["plivo", "exotel", "custom_sip"]
NumberStatus = Literal["available", "assigned", "reserved", "quarantine"]
OutboundCallStatus = Literal[
    "queued",
    "ringing",
    "in_progress",
    "completed",
    "no_answer",
    "busy",
    "failed",
    "cancelled",
]

_SQLITE_TELEPHONY_DDL = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS telephony_numbers (
    id TEXT PRIMARY KEY,
    e164_number TEXT NOT NULL,
    normalized_did TEXT NOT NULL UNIQUE,
    provider TEXT NOT NULL DEFAULT 'plivo',
    provider_number_id TEXT NOT NULL DEFAULT '',
    country TEXT NOT NULL DEFAULT 'IN',
    city TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'available',
    assigned_client_id TEXT NOT NULL DEFAULT '',
    assigned_branch_id TEXT,
    monthly_cost_inr REAL NOT NULL DEFAULT 0,
    capabilities TEXT NOT NULL DEFAULT '{"voice": true, "sms": false}',
    quarantine_until TEXT,
    webhook_verified_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_telephony_numbers_status ON telephony_numbers (status, provider, city);
CREATE INDEX IF NOT EXISTS idx_telephony_numbers_client ON telephony_numbers (assigned_client_id);
CREATE TABLE IF NOT EXISTS outbound_calls (
    id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    branch_id TEXT NOT NULL DEFAULT '',
    from_did TEXT NOT NULL,
    to_phone TEXT NOT NULL,
    purpose TEXT NOT NULL DEFAULT 'custom',
    caller_name TEXT NOT NULL DEFAULT '',
    lead_id TEXT NOT NULL DEFAULT '',
    workflow_run_id TEXT NOT NULL DEFAULT '',
    opportunity_id TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL DEFAULT '',
    prompt_context TEXT NOT NULL DEFAULT '{}',
    fallback_to_messaging INTEGER NOT NULL DEFAULT 0,
    fallback_message TEXT NOT NULL DEFAULT '',
    plivo_request_uuid TEXT NOT NULL DEFAULT '',
    plivo_call_uuid TEXT NOT NULL DEFAULT '',
    call_session_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'queued',
    hangup_cause TEXT NOT NULL DEFAULT '',
    duration_seconds INTEGER NOT NULL DEFAULT 0,
    error_detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_outbound_calls_client_created ON outbound_calls (client_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_outbound_calls_workflow_run ON outbound_calls (workflow_run_id);
CREATE INDEX IF NOT EXISTS idx_outbound_calls_plivo_uuids ON outbound_calls (plivo_call_uuid, plivo_request_uuid);
"""


class TelephonyPoolError(ValueError):
    """Base error for DID pool claim/release operations."""


class NoAvailableDIDError(TelephonyPoolError):
    """Raised when no unassigned DID is available to claim."""


class DIDConflictError(TelephonyPoolError):
    """Raised when a requested DID is already assigned or quarantined."""


class DIDQuotaExceededError(TelephonyPoolError):
    """Raised when a tenant exceeds their plan's included/allowed DID count."""


def normalize_did(phone: str) -> str:
    """Normalize a telephony DID to its canonical comparable digits (empty if < 7 digits)."""
    digits = re.sub(r"\D+", "", phone or "")
    if len(digits) < 7:
        return ""
    return digits[-10:] if len(digits) > 10 else digits


def format_e164(phone: str, *, default_country_code: str = "91") -> str:
    """Format a phone number into E.164 with leading `+`."""
    raw = (phone or "").strip()
    digits = re.sub(r"\D+", "", raw)
    if len(digits) < 7:
        raise ValueError(f"Invalid phone/DID number: {phone!r}")
    if len(digits) == 10 and default_country_code:
        return f"+{default_country_code}{digits}"
    return f"+{digits}"


def _parse_dt(val: Any) -> datetime | None:
    if val is None or val == "":
        return None
    if isinstance(val, datetime):
        return val if val.tzinfo else val.replace(tzinfo=UTC)
    dt = datetime.fromisoformat(str(val))
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _parse_json(val: Any) -> dict[str, Any]:
    if isinstance(val, dict):
        return val
    if isinstance(val, str) and val.strip():
        try:
            parsed = json.loads(val)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


@dataclass
class TelephonyNumberRecord:
    id: str
    e164_number: str
    normalized_did: str
    provider: str
    provider_number_id: str
    country: str
    city: str
    status: str
    assigned_client_id: str
    assigned_branch_id: str | None
    monthly_cost_inr: float
    capabilities: dict[str, Any] = field(default_factory=dict)
    quarantine_until: datetime | None = None
    webhook_verified_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "e164_number": self.e164_number,
            "normalized_did": self.normalized_did,
            "provider": self.provider,
            "provider_number_id": self.provider_number_id,
            "country": self.country,
            "city": self.city,
            "status": self.status,
            "assigned_client_id": self.assigned_client_id,
            "assigned_branch_id": self.assigned_branch_id,
            "monthly_cost_inr": self.monthly_cost_inr,
            "capabilities": self.capabilities,
            "quarantine_until": self.quarantine_until.isoformat() if self.quarantine_until else None,
            "webhook_verified_at": self.webhook_verified_at.isoformat() if self.webhook_verified_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


@dataclass
class DidRouteResolution:
    client_id: str
    branch_id: str | None
    e164_number: str
    normalized_did: str
    provider: str


@dataclass
class OutboundCallRecord:
    id: str
    client_id: str
    branch_id: str
    from_did: str
    to_phone: str
    purpose: str = "custom"
    caller_name: str = ""
    lead_id: str = ""
    workflow_run_id: str = ""
    opportunity_id: str = ""
    language: str = ""
    prompt_context: dict[str, Any] = field(default_factory=dict)
    fallback_to_messaging: bool = False
    fallback_message: str = ""
    plivo_request_uuid: str = ""
    plivo_call_uuid: str = ""
    call_session_id: str = ""
    status: str = "queued"
    hangup_cause: str = ""
    duration_seconds: int = 0
    error_detail: str = ""
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "client_id": self.client_id,
            "branch_id": self.branch_id,
            "from_did": self.from_did,
            "to_phone": self.to_phone,
            "purpose": self.purpose,
            "caller_name": self.caller_name,
            "lead_id": self.lead_id,
            "workflow_run_id": self.workflow_run_id,
            "opportunity_id": self.opportunity_id,
            "language": self.language,
            "prompt_context": self.prompt_context,
            "fallback_to_messaging": self.fallback_to_messaging,
            "fallback_message": self.fallback_message,
            "plivo_request_uuid": self.plivo_request_uuid,
            "plivo_call_uuid": self.plivo_call_uuid,
            "call_session_id": self.call_session_id,
            "status": self.status,
            "hangup_cause": self.hangup_cause,
            "duration_seconds": self.duration_seconds,
            "error_detail": self.error_detail,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


def _row_to_outbound_call(row: dict[str, Any] | sqlite3.Row) -> OutboundCallRecord:
    d = dict(row)
    return OutboundCallRecord(
        id=str(d["id"]),
        client_id=str(d["client_id"]),
        branch_id=str(d.get("branch_id") or ""),
        from_did=str(d["from_did"]),
        to_phone=str(d["to_phone"]),
        purpose=str(d.get("purpose") or "custom"),
        caller_name=str(d.get("caller_name") or ""),
        lead_id=str(d.get("lead_id") or ""),
        workflow_run_id=str(d.get("workflow_run_id") or ""),
        opportunity_id=str(d.get("opportunity_id") or ""),
        language=str(d.get("language") or ""),
        prompt_context=_parse_json(d.get("prompt_context")),
        fallback_to_messaging=bool(d.get("fallback_to_messaging")),
        fallback_message=str(d.get("fallback_message") or ""),
        plivo_request_uuid=str(d.get("plivo_request_uuid") or ""),
        plivo_call_uuid=str(d.get("plivo_call_uuid") or ""),
        call_session_id=str(d.get("call_session_id") or ""),
        status=str(d.get("status") or "queued"),
        hangup_cause=str(d.get("hangup_cause") or ""),
        duration_seconds=int(d.get("duration_seconds") or 0),
        error_detail=str(d.get("error_detail") or ""),
        created_at=_parse_dt(d.get("created_at")),
        updated_at=_parse_dt(d.get("updated_at")),
    )


def _row_to_record(row: dict[str, Any] | sqlite3.Row) -> TelephonyNumberRecord:
    d = dict(row)
    return TelephonyNumberRecord(
        id=str(d["id"]),
        e164_number=str(d["e164_number"]),
        normalized_did=str(d["normalized_did"]),
        provider=str(d.get("provider") or "plivo"),
        provider_number_id=str(d.get("provider_number_id") or ""),
        country=str(d.get("country") or "IN"),
        city=str(d.get("city") or ""),
        status=str(d.get("status") or "available"),
        assigned_client_id=str(d.get("assigned_client_id") or ""),
        assigned_branch_id=str(d["assigned_branch_id"]) if d.get("assigned_branch_id") else None,
        monthly_cost_inr=float(d.get("monthly_cost_inr") or 0.0),
        capabilities=_parse_json(d.get("capabilities")),
        quarantine_until=_parse_dt(d.get("quarantine_until")),
        webhook_verified_at=_parse_dt(d.get("webhook_verified_at")),
        created_at=_parse_dt(d.get("created_at")),
        updated_at=_parse_dt(d.get("updated_at")),
    )


class TelephonyStorage:
    """Manages the multi-tenant DID pool, atomic claiming, quarantine, and branch routing."""

    _initialized_sqlite_paths: ClassVar[set[tuple[str, int]]] = set()

    def __init__(
        self,
        *,
        database_url: str = "",
        sqlite_path: Path | str = "",
    ) -> None:
        self._database_url = (database_url or "").strip()
        raw_sqlite = "" if self._database_url else str(sqlite_path or "").strip()
        self._sqlite_path = Path(raw_sqlite) if raw_sqlite else None
        self._mem_conn: sqlite3.Connection | None = None

    def _sqlite_conn(self) -> sqlite3.Connection:
        if self._sqlite_path is None:
            if self._mem_conn is None:
                self._mem_conn = open_sqlite(Path(":memory:"), _SQLITE_TELEPHONY_DDL)
            return self._mem_conn
        return open_sqlite(
            self._sqlite_path,
            _SQLITE_TELEPHONY_DDL,
            initialized_paths=self._initialized_sqlite_paths,
        )

    def sync_numbers(self, numbers: list[dict[str, Any]]) -> dict[str, int]:
        """Upsert carrier/manual numbers into pool without overwriting existing tenant claims."""
        now = datetime.now(UTC)
        inserted = 0
        updated = 0
        for item in numbers:
            raw_num = str(item.get("e164_number") or "").strip()
            if not raw_num:
                continue
            e164 = format_e164(raw_num)
            norm = normalize_did(e164)
            if not norm:
                continue
            provider = str(item.get("provider") or "plivo").strip().lower()
            if provider not in {"plivo", "exotel", "custom_sip"}:
                provider = "plivo"
            provider_number_id = str(item.get("provider_number_id") or "").strip()
            country = str(item.get("country") or "IN").strip().upper() or "IN"
            city = str(item.get("city") or "").strip()
            monthly_cost = float(item.get("monthly_cost_inr") or 0.0)
            caps = item.get("capabilities")
            caps_json = json.dumps(caps if isinstance(caps, dict) else {"voice": True, "sms": False})
            initial_client = str(item.get("assigned_client_id") or "").strip()
            initial_status = "assigned" if initial_client else str(item.get("status") or "available")

            if self._database_url:
                with pg_connection(self._database_url, tenant_id="*") as conn, conn.cursor(row_factory=dict_row) as cur:
                    cur.execute("SELECT id, status, assigned_client_id FROM telephony_numbers WHERE normalized_did = %s", (norm,))
                    existing = cur.fetchone()
                    if existing is None:
                        cur.execute(
                            """
                            INSERT INTO telephony_numbers (
                                id, e164_number, normalized_did, provider, provider_number_id,
                                country, city, status, assigned_client_id, monthly_cost_inr,
                                capabilities, created_at, updated_at
                            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s)
                            """,
                            (
                                str(uuid4()), e164, norm, provider, provider_number_id,
                                country, city, initial_status, initial_client, monthly_cost,
                                caps_json, now, now,
                            ),
                        )
                        inserted += 1
                    else:
                        cur.execute(
                            """
                            UPDATE telephony_numbers SET
                                e164_number = %s,
                                provider = %s,
                                provider_number_id = CASE WHEN %s <> '' THEN %s ELSE provider_number_id END,
                                country = %s,
                                city = CASE WHEN %s <> '' THEN %s ELSE city END,
                                monthly_cost_inr = CASE WHEN %s > 0 THEN %s ELSE monthly_cost_inr END,
                                capabilities = %s::jsonb,
                                updated_at = %s
                            WHERE normalized_did = %s
                            """,
                            (
                                e164, provider, provider_number_id, provider_number_id,
                                country, city, city, monthly_cost, monthly_cost,
                                caps_json, now, norm,
                            ),
                        )
                        updated += 1
                    conn.commit()
            else:
                with self._sqlite_conn() as conn:
                    existing = conn.execute(
                        "SELECT id FROM telephony_numbers WHERE normalized_did = ?",
                        (norm,),
                    ).fetchone()
                    if existing is None:
                        conn.execute(
                            """
                            INSERT INTO telephony_numbers (
                                id, e164_number, normalized_did, provider, provider_number_id,
                                country, city, status, assigned_client_id, monthly_cost_inr,
                                capabilities, created_at, updated_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                str(uuid4()), e164, norm, provider, provider_number_id,
                                country, city, initial_status, initial_client, monthly_cost,
                                caps_json, now.isoformat(), now.isoformat(),
                            ),
                        )
                        inserted += 1
                    else:
                        conn.execute(
                            """
                            UPDATE telephony_numbers SET
                                e164_number = ?,
                                provider = ?,
                                provider_number_id = CASE WHEN ? <> '' THEN ? ELSE provider_number_id END,
                                country = ?,
                                city = CASE WHEN ? <> '' THEN ? ELSE city END,
                                monthly_cost_inr = CASE WHEN ? > 0 THEN ? ELSE monthly_cost_inr END,
                                capabilities = ?,
                                updated_at = ?
                            WHERE normalized_did = ?
                            """,
                            (
                                e164, provider, provider_number_id, provider_number_id,
                                country, city, city, monthly_cost, monthly_cost,
                                caps_json, now.isoformat(), norm,
                            ),
                        )
                        updated += 1
                    conn.commit()
        return {"inserted": inserted, "updated": updated, "total": inserted + updated}

    def list_numbers(
        self,
        *,
        status: str | None = None,
        client_id: str | None = None,
        provider: str | None = None,
    ) -> list[TelephonyNumberRecord]:
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append("status = %s" if self._database_url else "status = ?")
            params.append(status.strip().lower())
        if client_id is not None:
            clauses.append("assigned_client_id = %s" if self._database_url else "assigned_client_id = ?")
            params.append(client_id.strip())
        if provider:
            clauses.append("provider = %s" if self._database_url else "provider = ?")
            params.append(provider.strip().lower())
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        sql = f"SELECT * FROM telephony_numbers {where} ORDER BY updated_at DESC, e164_number ASC"
        if self._database_url:
            tenant_scope = client_id.strip() if client_id else "*"
            with pg_connection(self._database_url, tenant_id=tenant_scope, read_only=True) as conn, conn.cursor(row_factory=dict_row) as cur:
                cur.execute(sql, tuple(params))
                return [_row_to_record(r) for r in cur.fetchall()]
        with self._sqlite_conn() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()
            return [_row_to_record(r) for r in rows]

    def get_number(self, e164_or_did: str) -> TelephonyNumberRecord | None:
        norm = normalize_did(e164_or_did)
        if not norm:
            return None
        if self._database_url:
            with pg_connection(self._database_url, tenant_id="*", read_only=True) as conn, conn.cursor(row_factory=dict_row) as cur:
                cur.execute("SELECT * FROM telephony_numbers WHERE normalized_did = %s", (norm,))
                row = cur.fetchone()
                return _row_to_record(row) if row else None
        with self._sqlite_conn() as conn:
            row = conn.execute("SELECT * FROM telephony_numbers WHERE normalized_did = ?", (norm,)).fetchone()
            return _row_to_record(row) if row else None

    def _is_claimable(self, rec: TelephonyNumberRecord, now: datetime, *, allow_quarantined: bool) -> bool:
        if rec.status == "available":
            return True
        if rec.status == "quarantine":
            if allow_quarantined:
                return True
            if rec.quarantine_until is not None and rec.quarantine_until <= now:
                return True
        return False

    def claim_number(
        self,
        client_id: str,
        *,
        e164_number: str = "",
        branch_id: str | None = None,
        city: str = "",
        max_dids: int = 1,
        allow_quarantined: bool = False,
    ) -> TelephonyNumberRecord:
        clean_client = (client_id or "").strip()
        if not clean_client:
            raise TelephonyPoolError("client_id is required to claim a DID.")
        now = datetime.now(UTC)
        clean_branch = branch_id.strip() if branch_id and branch_id.strip() else None

        existing_for_tenant = self.list_numbers(status="assigned", client_id=clean_client)
        if len(existing_for_tenant) >= max(0, max_dids):
            raise DIDQuotaExceededError(
                f"Tenant {clean_client!r} has reached the plan limit of {max_dids} active DID(s)."
            )

        target_norm = normalize_did(e164_number) if e164_number.strip() else ""
        if e164_number.strip() and not target_norm:
            raise TelephonyPoolError(f"Invalid DID number: {e164_number!r}")

        if self._database_url:
            with pg_connection(self._database_url, tenant_id="*") as conn, conn.cursor(row_factory=dict_row) as cur:
                if target_norm:
                    cur.execute(
                        "SELECT * FROM telephony_numbers WHERE normalized_did = %s FOR UPDATE",
                        (target_norm,),
                    )
                    row = cur.fetchone()
                    if row is None:
                        raise NoAvailableDIDError(f"DID {e164_number!r} is not in the telephony pool.")
                    rec = _row_to_record(row)
                    if not self._is_claimable(rec, now, allow_quarantined=allow_quarantined):
                        raise DIDConflictError(
                            f"DID {rec.e164_number} is currently {rec.status}"
                            + (f" (assigned to {rec.assigned_client_id})" if rec.assigned_client_id else ".")
                        )
                    target_id = rec.id
                else:
                    cur.execute(
                        """
                        SELECT * FROM telephony_numbers
                        WHERE status = 'available'
                           OR (status = 'quarantine' AND (%s OR (quarantine_until IS NOT NULL AND quarantine_until <= %s)))
                        ORDER BY
                            CASE WHEN %s <> '' AND LOWER(city) = LOWER(%s) THEN 0 ELSE 1 END,
                            status ASC,
                            created_at ASC
                        LIMIT 1
                        FOR UPDATE SKIP LOCKED
                        """,
                        (allow_quarantined, now, city.strip(), city.strip()),
                    )
                    row = cur.fetchone()
                    if row is None:
                        raise NoAvailableDIDError("No available DIDs left in the telephony pool.")
                    target_id = str(row["id"])

                cur.execute(
                    """
                    UPDATE telephony_numbers SET
                        status = 'assigned',
                        assigned_client_id = %s,
                        assigned_branch_id = %s,
                        quarantine_until = NULL,
                        updated_at = %s
                    WHERE id = %s
                    RETURNING *
                    """,
                    (clean_client, clean_branch, now, target_id),
                )
                updated_row = cur.fetchone()
                conn.commit()
                assert updated_row is not None
                return _row_to_record(updated_row)

        with self._sqlite_conn() as conn:
            if target_norm:
                row = conn.execute(
                    "SELECT * FROM telephony_numbers WHERE normalized_did = ?",
                    (target_norm,),
                ).fetchone()
                if row is None:
                    raise NoAvailableDIDError(f"DID {e164_number!r} is not in the telephony pool.")
                rec = _row_to_record(row)
                if not self._is_claimable(rec, now, allow_quarantined=allow_quarantined):
                    raise DIDConflictError(
                        f"DID {rec.e164_number} is currently {rec.status}"
                        + (f" (assigned to {rec.assigned_client_id})" if rec.assigned_client_id else ".")
                    )
                target_id = rec.id
            else:
                all_rows = conn.execute(
                    "SELECT * FROM telephony_numbers ORDER BY created_at ASC"
                ).fetchall()
                candidates = [
                    _row_to_record(r)
                    for r in all_rows
                    if self._is_claimable(_row_to_record(r), now, allow_quarantined=allow_quarantined)
                ]
                if not candidates:
                    raise NoAvailableDIDError("No available DIDs left in the telephony pool.")
                city_clean = city.strip().lower()
                candidates.sort(
                    key=lambda r: (
                        0 if (city_clean and r.city.strip().lower() == city_clean) else 1,
                        0 if r.status == "available" else 1,
                    )
                )
                target_id = candidates[0].id

            conn.execute(
                """
                UPDATE telephony_numbers SET
                    status = 'assigned',
                    assigned_client_id = ?,
                    assigned_branch_id = ?,
                    quarantine_until = NULL,
                    updated_at = ?
                WHERE id = ?
                """,
                (clean_client, clean_branch, now.isoformat(), target_id),
            )
            conn.commit()
            updated = conn.execute(
                "SELECT * FROM telephony_numbers WHERE id = ?", (target_id,)
            ).fetchone()
            assert updated is not None
            return _row_to_record(updated)

    def release_number(
        self,
        client_id: str,
        e164_or_did: str,
        *,
        quarantine_hours: int = 24,
    ) -> TelephonyNumberRecord:
        norm = normalize_did(e164_or_did)
        if not norm:
            raise TelephonyPoolError(f"Invalid DID number: {e164_or_did!r}")
        now = datetime.now(UTC)
        new_status = "quarantine" if quarantine_hours > 0 else "available"
        q_until = now + timedelta(hours=max(0, quarantine_hours)) if quarantine_hours > 0 else None

        if self._database_url:
            with pg_connection(self._database_url, tenant_id="*") as conn, conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM telephony_numbers WHERE normalized_did = %s FOR UPDATE",
                    (norm,),
                )
                row = cur.fetchone()
                if row is None:
                    raise NoAvailableDIDError(f"DID {e164_or_did!r} not found.")
                if client_id != "*" and row["assigned_client_id"] != client_id:
                    raise DIDConflictError("Cannot release a DID owned by another tenant.")
                cur.execute(
                    """
                    UPDATE telephony_numbers SET
                        status = %s,
                        assigned_client_id = '',
                        assigned_branch_id = NULL,
                        quarantine_until = %s,
                        updated_at = %s
                    WHERE id = %s
                    RETURNING *
                    """,
                    (new_status, q_until, now, row["id"]),
                )
                updated_row = cur.fetchone()
                conn.commit()
                assert updated_row is not None
                return _row_to_record(updated_row)

        with self._sqlite_conn() as conn:
            row = conn.execute(
                "SELECT * FROM telephony_numbers WHERE normalized_did = ?",
                (norm,),
            ).fetchone()
            if row is None:
                raise NoAvailableDIDError(f"DID {e164_or_did!r} not found.")
            if client_id != "*" and row["assigned_client_id"] != client_id:
                raise DIDConflictError("Cannot release a DID owned by another tenant.")
            conn.execute(
                """
                UPDATE telephony_numbers SET
                    status = ?,
                    assigned_client_id = '',
                    assigned_branch_id = NULL,
                    quarantine_until = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (new_status, q_until.isoformat() if q_until else None, now.isoformat(), row["id"]),
            )
            conn.commit()
            updated = conn.execute(
                "SELECT * FROM telephony_numbers WHERE id = ?", (row["id"],)
            ).fetchone()
            assert updated is not None
            return _row_to_record(updated)

    def mark_webhook_verified(self, e164_or_did: str) -> bool:
        norm = normalize_did(e164_or_did)
        if not norm:
            return False
        now = datetime.now(UTC)
        if self._database_url:
            with pg_connection(self._database_url, tenant_id="*") as conn, conn.cursor() as cur:
                cur.execute(
                    "UPDATE telephony_numbers SET webhook_verified_at = %s, updated_at = %s WHERE normalized_did = %s",
                    (now, now, norm),
                )
                ok = (cur.rowcount or 0) > 0
                conn.commit()
                return ok
        with self._sqlite_conn() as conn:
            cur = conn.execute(
                "UPDATE telephony_numbers SET webhook_verified_at = ?, updated_at = ? WHERE normalized_did = ?",
                (now.isoformat(), now.isoformat(), norm),
            )
            conn.commit()
            return (cur.rowcount or 0) > 0

    def resolve_did_route(self, called_did: str) -> DidRouteResolution | None:
        """Resolve an inbound DID to `(client_id, branch_id)` via pool or branches table."""
        norm = normalize_did(called_did)
        if not norm:
            return None
        if self._database_url:
            with pg_connection(self._database_url, tenant_id="*", read_only=True) as conn, conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """
                    SELECT assigned_client_id, assigned_branch_id, e164_number, normalized_did, provider
                    FROM telephony_numbers
                    WHERE normalized_did = %s AND status = 'assigned' AND assigned_client_id <> ''
                    LIMIT 1
                    """,
                    (norm,),
                )
                row = cur.fetchone()
                if row:
                    return DidRouteResolution(
                        client_id=str(row["assigned_client_id"]),
                        branch_id=str(row["assigned_branch_id"]) if row.get("assigned_branch_id") else None,
                        e164_number=str(row["e164_number"]),
                        normalized_did=str(row["normalized_did"]),
                        provider=str(row["provider"]),
                    )
                cur.execute(
                    "SELECT id, client_id, telephony_did FROM branches WHERE is_active = TRUE AND telephony_did <> ''"
                )
                for b in cur.fetchall():
                    if normalize_did(str(b["telephony_did"])) == norm:
                        return DidRouteResolution(
                            client_id=str(b["client_id"]),
                            branch_id=str(b["id"]),
                            e164_number=str(b["telephony_did"]),
                            normalized_did=norm,
                            provider="plivo",
                        )
            return None

        with self._sqlite_conn() as conn:
            row = conn.execute(
                """
                SELECT assigned_client_id, assigned_branch_id, e164_number, normalized_did, provider
                FROM telephony_numbers
                WHERE normalized_did = ? AND status = 'assigned' AND assigned_client_id <> ''
                LIMIT 1
                """,
                (norm,),
            ).fetchone()
            if row:
                return DidRouteResolution(
                    client_id=str(row["assigned_client_id"]),
                    branch_id=str(row["assigned_branch_id"]) if row["assigned_branch_id"] else None,
                    e164_number=str(row["e164_number"]),
                    normalized_did=str(row["normalized_did"]),
                    provider=str(row["provider"]),
                )
            has_branches = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='branches'"
            ).fetchone()
            if has_branches:
                for b in conn.execute(
                    "SELECT id, client_id, telephony_did FROM branches WHERE is_active = 1 AND telephony_did <> ''"
                ).fetchall():
                    if normalize_did(str(b["telephony_did"])) == norm:
                        return DidRouteResolution(
                            client_id=str(b["client_id"]),
                            branch_id=str(b["id"]),
                            e164_number=str(b["telephony_did"]),
                            normalized_did=norm,
                            provider="plivo",
                        )
        return None

    def resolve_tenant_outbound_did(
        self,
        client_id: str,
        *,
        preferred_did: str = "",
        config_did: str = "",
        branch_id: str = "",
    ) -> tuple[str, str]:
        """Resolve an assigned outbound DID and branch_id for a tenant."""
        assigned = self.list_numbers(status="assigned", client_id=client_id)
        if preferred_did.strip():
            pref_norm = normalize_did(preferred_did)
            if not pref_norm:
                raise TelephonyPoolError(f"Invalid outbound DID: {preferred_did!r}")
            for rec in assigned:
                if rec.normalized_did == pref_norm:
                    return rec.e164_number, (rec.assigned_branch_id or branch_id or "")
            if config_did.strip() and normalize_did(config_did) == pref_norm:
                return format_e164(config_did), branch_id
            raise DIDConflictError(f"DID {preferred_did!r} is not assigned to client {client_id!r}.")

        if branch_id.strip():
            for rec in assigned:
                if (rec.assigned_branch_id or "") == branch_id.strip():
                    return rec.e164_number, branch_id.strip()
        if assigned:
            return assigned[0].e164_number, (assigned[0].assigned_branch_id or branch_id or "")
        if config_did.strip():
            return format_e164(config_did), branch_id
        raise NoAvailableDIDError(f"No outbound DID assigned for client {client_id!r}.")

    def create_outbound_call(
        self,
        *,
        client_id: str,
        from_did: str,
        to_phone: str,
        branch_id: str = "",
        purpose: str = "custom",
        caller_name: str = "",
        lead_id: str = "",
        workflow_run_id: str = "",
        opportunity_id: str = "",
        language: str = "",
        prompt_context: dict[str, Any] | None = None,
        fallback_to_messaging: bool = False,
        fallback_message: str = "",
    ) -> OutboundCallRecord:
        """Persist a new outbound AI voice call record in `queued` state."""
        outbound_id = str(uuid4())
        now = datetime.now(UTC)
        ctx_dict = dict(prompt_context or {})
        ctx_json = json.dumps(ctx_dict)
        clean_from = format_e164(from_did)
        clean_to = format_e164(to_phone)
        clean_purpose = (purpose or "custom").strip()[:64] or "custom"
        clean_lang = (language or "").strip()[:16]

        if self._database_url:
            with pg_connection(self._database_url, tenant_id=client_id) as conn, conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """
                    INSERT INTO outbound_calls (
                        id, client_id, branch_id, from_did, to_phone, purpose,
                        caller_name, lead_id, workflow_run_id, opportunity_id,
                        language, prompt_context, fallback_to_messaging, fallback_message,
                        status, created_at, updated_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, 'queued', %s, %s)
                    RETURNING *
                    """,
                    (
                        outbound_id, client_id, branch_id, clean_from, clean_to, clean_purpose,
                        caller_name.strip(), lead_id.strip(), workflow_run_id.strip(), opportunity_id.strip(),
                        clean_lang, ctx_json, bool(fallback_to_messaging), fallback_message.strip(),
                        now, now,
                    ),
                )
                row = cur.fetchone()
                conn.commit()
                assert row is not None
                return _row_to_outbound_call(row)

        with self._sqlite_conn() as conn:
            conn.execute(
                """
                INSERT INTO outbound_calls (
                    id, client_id, branch_id, from_did, to_phone, purpose,
                    caller_name, lead_id, workflow_run_id, opportunity_id,
                    language, prompt_context, fallback_to_messaging, fallback_message,
                    status, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?)
                """,
                (
                    outbound_id, client_id, branch_id, clean_from, clean_to, clean_purpose,
                    caller_name.strip(), lead_id.strip(), workflow_run_id.strip(), opportunity_id.strip(),
                    clean_lang, ctx_json, 1 if fallback_to_messaging else 0, fallback_message.strip(),
                    now.isoformat(), now.isoformat(),
                ),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM outbound_calls WHERE id = ?", (outbound_id,)).fetchone()
            assert row is not None
            return _row_to_outbound_call(row)

    def get_outbound_call(
        self,
        outbound_id: str,
        *,
        client_id: str | None = None,
    ) -> OutboundCallRecord | None:
        """Fetch an outbound call record by ID (optionally scoped to `client_id`)."""
        oid = (outbound_id or "").strip()
        if not oid:
            return None
        if self._database_url:
            try:
                UUID(oid)
            except ValueError:
                return None
            tid = client_id or "*"
            with pg_connection(self._database_url, tenant_id=tid, read_only=True) as conn, conn.cursor(row_factory=dict_row) as cur:
                if client_id:
                    cur.execute(
                        "SELECT * FROM outbound_calls WHERE id = %s AND client_id = %s",
                        (oid, client_id),
                    )
                else:
                    cur.execute("SELECT * FROM outbound_calls WHERE id = %s", (oid,))
                row = cur.fetchone()
                return _row_to_outbound_call(row) if row else None

        with self._sqlite_conn() as conn:
            if client_id:
                row = conn.execute(
                    "SELECT * FROM outbound_calls WHERE id = ? AND client_id = ?",
                    (oid, client_id),
                ).fetchone()
            else:
                row = conn.execute("SELECT * FROM outbound_calls WHERE id = ?", (oid,)).fetchone()
            return _row_to_outbound_call(row) if row else None

    def update_outbound_call(
        self,
        outbound_id: str,
        *,
        client_id: str | None = None,
        status: OutboundCallStatus | None = None,
        plivo_request_uuid: str | None = None,
        plivo_call_uuid: str | None = None,
        call_session_id: str | None = None,
        hangup_cause: str | None = None,
        duration_seconds: int | None = None,
        error_detail: str | None = None,
    ) -> OutboundCallRecord | None:
        """Update status, carrier UUIDs, or linked session metadata on an outbound call."""
        oid = (outbound_id or "").strip()
        if not oid:
            return None
        now = datetime.now(UTC)
        updates: dict[str, Any] = {"updated_at": now if self._database_url else now.isoformat()}
        if status is not None:
            updates["status"] = status
        if plivo_request_uuid is not None:
            updates["plivo_request_uuid"] = plivo_request_uuid.strip()
        if plivo_call_uuid is not None:
            updates["plivo_call_uuid"] = plivo_call_uuid.strip()
        if call_session_id is not None:
            updates["call_session_id"] = call_session_id.strip()
        if hangup_cause is not None:
            updates["hangup_cause"] = hangup_cause.strip()
        if duration_seconds is not None:
            updates["duration_seconds"] = max(0, int(duration_seconds))
        if error_detail is not None:
            updates["error_detail"] = error_detail.strip()[:400]

        if self._database_url:
            tid = client_id or "*"
            set_clauses = [f"{col} = %s" for col in updates]
            params = list(updates.values()) + [oid]
            where_sql = "id = %s"
            if client_id:
                where_sql += " AND client_id = %s"
                params.append(client_id)
            with pg_connection(self._database_url, tenant_id=tid) as conn, conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    f"UPDATE outbound_calls SET {', '.join(set_clauses)} WHERE {where_sql} RETURNING *",
                    params,
                )
                row = cur.fetchone()
                conn.commit()
                return _row_to_outbound_call(row) if row else None

        set_clauses = [f"{col} = ?" for col in updates]
        params = list(updates.values()) + [oid]
        where_sql = "id = ?"
        if client_id:
            where_sql += " AND client_id = ?"
            params.append(client_id)
        with self._sqlite_conn() as conn:
            conn.execute(f"UPDATE outbound_calls SET {', '.join(set_clauses)} WHERE {where_sql}", params)
            conn.commit()
            row = conn.execute("SELECT * FROM outbound_calls WHERE id = ?", (oid,)).fetchone()
            if row and client_id and row["client_id"] != client_id:
                return None
            return _row_to_outbound_call(row) if row else None

    def list_outbound_calls(self, client_id: str, *, limit: int = 50) -> list[OutboundCallRecord]:
        """List recent outbound calls for a tenant ordered newest first."""
        safe_limit = max(1, min(limit, 200))
        if self._database_url:
            with pg_connection(self._database_url, tenant_id=client_id, read_only=True) as conn, conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM outbound_calls WHERE client_id = %s ORDER BY created_at DESC LIMIT %s",
                    (client_id, safe_limit),
                )
                return [_row_to_outbound_call(r) for r in cur.fetchall()]

        with self._sqlite_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM outbound_calls WHERE client_id = ? ORDER BY created_at DESC LIMIT ?",
                (client_id, safe_limit),
            ).fetchall()
            return [_row_to_outbound_call(r) for r in rows]
