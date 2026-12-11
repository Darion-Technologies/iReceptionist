"""PostgreSQL and SQLite storage for per-tenant WhatsApp channels, logs, and opt-outs."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, ClassVar
from uuid import uuid4

from psycopg.rows import dict_row

from ireceptionist.integrations.crypto import (
    CredentialEncryptionError,
    decrypt_secret,
    mask_secret,
)
from ireceptionist.integrations.pg_pool import pg_connection
from ireceptionist.integrations.sqlite_helpers import open_sqlite
from ireceptionist.integrations.telephony_storage import normalize_did

_SQLITE_WHATSAPP_DDL = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS tenant_whatsapp_channels (
    client_id TEXT PRIMARY KEY,
    mode TEXT NOT NULL DEFAULT 'platform_shared',
    display_number TEXT NOT NULL DEFAULT '',
    waba_id TEXT NOT NULL DEFAULT '',
    phone_number_id TEXT NOT NULL DEFAULT '',
    access_token_enc TEXT NOT NULL DEFAULT '',
    msg91_integrated_number TEXT NOT NULL DEFAULT '',
    template_map TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'active',
    last_error TEXT NOT NULL DEFAULT '',
    last_verified_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messaging_logs (
    id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    channel TEXT NOT NULL,
    purpose TEXT NOT NULL DEFAULT 'visit_confirm',
    recipient_phone TEXT NOT NULL,
    provider TEXT NOT NULL,
    provider_message_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'sent',
    error_detail TEXT NOT NULL DEFAULT '',
    metadata TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messaging_logs_client_created ON messaging_logs (client_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_messaging_logs_provider_msg_id ON messaging_logs (provider_message_id);
CREATE TABLE IF NOT EXISTS messaging_opt_outs (
    client_id TEXT NOT NULL,
    normalized_phone TEXT NOT NULL,
    channel TEXT NOT NULL DEFAULT 'whatsapp',
    reason TEXT NOT NULL DEFAULT 'user_stop',
    opted_out_at TEXT NOT NULL,
    PRIMARY KEY (client_id, normalized_phone, channel)
);
"""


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
class TenantWhatsAppChannel:
    client_id: str
    mode: str = "platform_shared"
    display_number: str = ""
    waba_id: str = ""
    phone_number_id: str = ""
    access_token_enc: str = ""
    msg91_integrated_number: str = ""
    template_map: dict[str, str] = field(default_factory=dict)
    status: str = "active"
    last_error: str = ""
    last_verified_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def to_public_dict(self, *, encryption_key: str = "") -> dict[str, Any]:
        masked = ""
        if self.access_token_enc and encryption_key:
            try:
                masked = mask_secret(decrypt_secret(self.access_token_enc, encryption_key))
            except CredentialEncryptionError:
                masked = "****"
        elif self.access_token_enc:
            masked = "****"
        return {
            "client_id": self.client_id,
            "mode": self.mode,
            "display_number": self.display_number,
            "waba_id": self.waba_id,
            "phone_number_id": self.phone_number_id,
            "has_access_token": bool(self.access_token_enc),
            "masked_token": masked,
            "msg91_integrated_number": self.msg91_integrated_number,
            "template_map": self.template_map,
            "status": self.status,
            "last_error": self.last_error,
            "last_verified_at": self.last_verified_at.isoformat() if self.last_verified_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


@dataclass
class MessagingLogRecord:
    id: str
    client_id: str
    channel: str
    purpose: str
    recipient_phone: str
    provider: str
    provider_message_id: str
    status: str
    error_detail: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "client_id": self.client_id,
            "channel": self.channel,
            "purpose": self.purpose,
            "recipient_phone": self.recipient_phone,
            "provider": self.provider,
            "provider_message_id": self.provider_message_id,
            "status": self.status,
            "error_detail": self.error_detail,
            "metadata": self.metadata,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


def _row_to_channel(row: dict[str, Any] | sqlite3.Row) -> TenantWhatsAppChannel:
    d = dict(row)
    raw_map = _parse_json(d.get("template_map"))
    return TenantWhatsAppChannel(
        client_id=str(d["client_id"]),
        mode=str(d.get("mode") or "platform_shared"),
        display_number=str(d.get("display_number") or ""),
        waba_id=str(d.get("waba_id") or ""),
        phone_number_id=str(d.get("phone_number_id") or ""),
        access_token_enc=str(d.get("access_token_enc") or ""),
        msg91_integrated_number=str(d.get("msg91_integrated_number") or ""),
        template_map={str(k): str(v) for k, v in raw_map.items()},
        status=str(d.get("status") or "active"),
        last_error=str(d.get("last_error") or ""),
        last_verified_at=_parse_dt(d.get("last_verified_at")),
        created_at=_parse_dt(d.get("created_at")),
        updated_at=_parse_dt(d.get("updated_at")),
    )


def _row_to_log(row: dict[str, Any] | sqlite3.Row) -> MessagingLogRecord:
    d = dict(row)
    return MessagingLogRecord(
        id=str(d["id"]),
        client_id=str(d["client_id"]),
        channel=str(d["channel"]),
        purpose=str(d.get("purpose") or "visit_confirm"),
        recipient_phone=str(d.get("recipient_phone") or ""),
        provider=str(d.get("provider") or ""),
        provider_message_id=str(d.get("provider_message_id") or ""),
        status=str(d.get("status") or "sent"),
        error_detail=str(d.get("error_detail") or ""),
        metadata=_parse_json(d.get("metadata")),
        created_at=_parse_dt(d.get("created_at")),
        updated_at=_parse_dt(d.get("updated_at")),
    )


class WhatsAppStorage:
    """Manages per-tenant WhatsApp channel configs, outbound logs, and opt-out registry."""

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
                self._mem_conn = open_sqlite(Path(":memory:"), _SQLITE_WHATSAPP_DDL)
            return self._mem_conn
        return open_sqlite(
            self._sqlite_path,
            _SQLITE_WHATSAPP_DDL,
            initialized_paths=self._initialized_sqlite_paths,
        )

    def get_channel(self, client_id: str) -> TenantWhatsAppChannel | None:
        clean = (client_id or "").strip()
        if not clean:
            return None
        if self._database_url:
            with pg_connection(self._database_url, tenant_id=clean, read_only=True) as conn, conn.cursor(row_factory=dict_row) as cur:
                cur.execute("SELECT * FROM tenant_whatsapp_channels WHERE client_id = %s", (clean,))
                row = cur.fetchone()
                return _row_to_channel(row) if row else None
        with self._sqlite_conn() as conn:
            row = conn.execute(
                "SELECT * FROM tenant_whatsapp_channels WHERE client_id = ?", (clean,)
            ).fetchone()
            return _row_to_channel(row) if row else None

    def upsert_channel(
        self,
        client_id: str,
        *,
        mode: str = "platform_shared",
        display_number: str = "",
        waba_id: str = "",
        phone_number_id: str = "",
        access_token_enc: str | None = None,
        msg91_integrated_number: str = "",
        template_map: dict[str, str] | None = None,
        status: str = "active",
        last_error: str = "",
        verified: bool = False,
    ) -> TenantWhatsAppChannel:
        clean = (client_id or "").strip()
        if not clean:
            raise ValueError("client_id is required.")
        now = datetime.now(UTC)
        existing = self.get_channel(clean)
        token_enc_final = (
            access_token_enc
            if access_token_enc is not None
            else (existing.access_token_enc if existing else "")
        )
        tpl_json = json.dumps(template_map if template_map is not None else (existing.template_map if existing else {}))
        verified_at = now if verified else (existing.last_verified_at if existing else None)

        if self._database_url:
            with pg_connection(self._database_url, tenant_id=clean) as conn, conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """
                    INSERT INTO tenant_whatsapp_channels (
                        client_id, mode, display_number, waba_id, phone_number_id,
                        access_token_enc, msg91_integrated_number, template_map,
                        status, last_error, last_verified_at, created_at, updated_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s)
                    ON CONFLICT (client_id) DO UPDATE SET
                        mode = EXCLUDED.mode,
                        display_number = EXCLUDED.display_number,
                        waba_id = EXCLUDED.waba_id,
                        phone_number_id = EXCLUDED.phone_number_id,
                        access_token_enc = EXCLUDED.access_token_enc,
                        msg91_integrated_number = EXCLUDED.msg91_integrated_number,
                        template_map = EXCLUDED.template_map,
                        status = EXCLUDED.status,
                        last_error = EXCLUDED.last_error,
                        last_verified_at = EXCLUDED.last_verified_at,
                        updated_at = EXCLUDED.updated_at
                    RETURNING *
                    """,
                    (
                        clean, mode, display_number.strip(), waba_id.strip(), phone_number_id.strip(),
                        token_enc_final, msg91_integrated_number.strip(), tpl_json,
                        status, last_error, verified_at, now, now,
                    ),
                )
                row = cur.fetchone()
                conn.commit()
                assert row is not None
                return _row_to_channel(row)

        with self._sqlite_conn() as conn:
            conn.execute(
                """
                INSERT INTO tenant_whatsapp_channels (
                    client_id, mode, display_number, waba_id, phone_number_id,
                    access_token_enc, msg91_integrated_number, template_map,
                    status, last_error, last_verified_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (client_id) DO UPDATE SET
                    mode = excluded.mode,
                    display_number = excluded.display_number,
                    waba_id = excluded.waba_id,
                    phone_number_id = excluded.phone_number_id,
                    access_token_enc = excluded.access_token_enc,
                    msg91_integrated_number = excluded.msg91_integrated_number,
                    template_map = excluded.template_map,
                    status = excluded.status,
                    last_error = excluded.last_error,
                    last_verified_at = excluded.last_verified_at,
                    updated_at = excluded.updated_at
                """,
                (
                    clean, mode, display_number.strip(), waba_id.strip(), phone_number_id.strip(),
                    token_enc_final, msg91_integrated_number.strip(), tpl_json,
                    status, last_error, verified_at.isoformat() if verified_at else None,
                    now.isoformat(), now.isoformat(),
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM tenant_whatsapp_channels WHERE client_id = ?", (clean,)
            ).fetchone()
            assert row is not None
            return _row_to_channel(row)

    def record_message_log(
        self,
        *,
        client_id: str,
        channel: str,
        purpose: str,
        recipient_phone: str,
        provider: str,
        status: str,
        provider_message_id: str = "",
        error_detail: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> str:
        log_id = str(uuid4())
        now = datetime.now(UTC)
        meta_json = json.dumps(metadata or {})
        clean_client = (client_id or "*").strip() or "*"
        if self._database_url:
            with pg_connection(self._database_url, tenant_id=clean_client) as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO messaging_logs (
                        id, client_id, channel, purpose, recipient_phone,
                        provider, provider_message_id, status, error_detail,
                        metadata, created_at, updated_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s)
                    """,
                    (
                        log_id, clean_client, channel, purpose, recipient_phone.strip(),
                        provider, provider_message_id.strip(), status, error_detail[:500],
                        meta_json, now, now,
                    ),
                )
                conn.commit()
            return log_id
        with self._sqlite_conn() as conn:
            conn.execute(
                """
                INSERT INTO messaging_logs (
                    id, client_id, channel, purpose, recipient_phone,
                    provider, provider_message_id, status, error_detail,
                    metadata, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    log_id, clean_client, channel, purpose, recipient_phone.strip(),
                    provider, provider_message_id.strip(), status, error_detail[:500],
                    meta_json, now.isoformat(), now.isoformat(),
                ),
            )
            conn.commit()
        return log_id

    def update_message_status(
        self,
        provider_message_id: str,
        status: str,
        error_detail: str = "",
    ) -> bool:
        msg_id = (provider_message_id or "").strip()
        if not msg_id:
            return False
        now = datetime.now(UTC)
        if self._database_url:
            with pg_connection(self._database_url, tenant_id="*") as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE messaging_logs SET
                        status = %s,
                        error_detail = CASE WHEN %s <> '' THEN %s ELSE error_detail END,
                        updated_at = %s
                    WHERE provider_message_id = %s
                    """,
                    (status, error_detail[:500], error_detail[:500], now, msg_id),
                )
                ok = (cur.rowcount or 0) > 0
                conn.commit()
                return ok
        with self._sqlite_conn() as conn:
            cur = conn.execute(
                """
                UPDATE messaging_logs SET
                    status = ?,
                    error_detail = CASE WHEN ? <> '' THEN ? ELSE error_detail END,
                    updated_at = ?
                WHERE provider_message_id = ?
                """,
                (status, error_detail[:500], error_detail[:500], now.isoformat(), msg_id),
            )
            conn.commit()
            return (cur.rowcount or 0) > 0

    def list_message_logs(self, client_id: str, *, limit: int = 50) -> list[MessagingLogRecord]:
        clean = (client_id or "").strip()
        cap = max(1, min(limit, 200))
        if self._database_url:
            with pg_connection(self._database_url, tenant_id=clean, read_only=True) as conn, conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM messaging_logs WHERE client_id = %s ORDER BY created_at DESC LIMIT %s",
                    (clean, cap),
                )
                return [_row_to_log(r) for r in cur.fetchall()]
        with self._sqlite_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM messaging_logs WHERE client_id = ? ORDER BY created_at DESC LIMIT ?",
                (clean, cap),
            ).fetchall()
            return [_row_to_log(r) for r in rows]

    def count_recent_messages(self, client_id: str, *, hours: int = 24, purpose: str | None = None) -> int:
        clean = (client_id or "").strip()
        cutoff = datetime.now(UTC)
        from datetime import timedelta
        since = cutoff - timedelta(hours=max(1, hours))
        if self._database_url:
            with pg_connection(self._database_url, tenant_id=clean, read_only=True) as conn, conn.cursor() as cur:
                if purpose:
                    cur.execute(
                        "SELECT COUNT(*) FROM messaging_logs WHERE client_id = %s AND created_at >= %s AND purpose = %s",
                        (clean, since, purpose),
                    )
                else:
                    cur.execute(
                        "SELECT COUNT(*) FROM messaging_logs WHERE client_id = %s AND created_at >= %s",
                        (clean, since),
                    )
                row = cur.fetchone()
                return int(row[0]) if row else 0
        with self._sqlite_conn() as conn:
            if purpose:
                row = conn.execute(
                    "SELECT COUNT(*) FROM messaging_logs WHERE client_id = ? AND created_at >= ? AND purpose = ?",
                    (clean, since.isoformat(), purpose),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT COUNT(*) FROM messaging_logs WHERE client_id = ? AND created_at >= ?",
                    (clean, since.isoformat()),
                ).fetchone()
            return int(row[0]) if row else 0

    def is_opted_out(self, client_id: str, phone: str, *, channel: str = "whatsapp") -> bool:
        norm = normalize_did(phone)
        clean = (client_id or "").strip()
        if not (norm and clean):
            return False
        if self._database_url:
            with pg_connection(self._database_url, tenant_id="*", read_only=True) as conn, conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM messaging_opt_outs WHERE client_id IN (%s, '*') AND normalized_phone = %s AND channel = %s LIMIT 1",
                    (clean, norm, channel),
                )
                return cur.fetchone() is not None
        with self._sqlite_conn() as conn:
            row = conn.execute(
                "SELECT 1 FROM messaging_opt_outs WHERE client_id IN (?, '*') AND normalized_phone = ? AND channel = ? LIMIT 1",
                (clean, norm, channel),
            ).fetchone()
            return row is not None

    def set_opt_out(
        self,
        client_id: str,
        phone: str,
        *,
        opted_out: bool = True,
        channel: str = "whatsapp",
        reason: str = "user_stop",
    ) -> None:
        norm = normalize_did(phone)
        clean = (client_id or "").strip()
        if not (norm and clean):
            return
        now = datetime.now(UTC)
        if self._database_url:
            with pg_connection(self._database_url, tenant_id=clean) as conn, conn.cursor() as cur:
                if opted_out:
                    cur.execute(
                        """
                        INSERT INTO messaging_opt_outs (client_id, normalized_phone, channel, reason, opted_out_at)
                        VALUES (%s, %s, %s, %s, %s)
                        ON CONFLICT (client_id, normalized_phone, channel) DO UPDATE SET
                            reason = EXCLUDED.reason,
                            opted_out_at = EXCLUDED.opted_out_at
                        """,
                        (clean, norm, channel, reason, now),
                    )
                else:
                    cur.execute(
                        "DELETE FROM messaging_opt_outs WHERE client_id = %s AND normalized_phone = %s AND channel = %s",
                        (clean, norm, channel),
                    )
                conn.commit()
            return
        with self._sqlite_conn() as conn:
            if opted_out:
                conn.execute(
                    """
                    INSERT INTO messaging_opt_outs (client_id, normalized_phone, channel, reason, opted_out_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT (client_id, normalized_phone, channel) DO UPDATE SET
                        reason = excluded.reason,
                        opted_out_at = excluded.opted_out_at
                    """,
                    (clean, norm, channel, reason, now.isoformat()),
                )
            else:
                conn.execute(
                    "DELETE FROM messaging_opt_outs WHERE client_id = ? AND normalized_phone = ? AND channel = ?",
                    (clean, norm, channel),
                )
            conn.commit()

    def erase_phone_records(self, client_id: str, phone: str) -> int:
        """Scrub recipient phone from messaging logs and opt-outs for DPDP compliance."""
        norm = normalize_did(phone)
        clean = (client_id or "").strip()
        if not (norm and clean):
            return 0
        total = 0
        if self._database_url:
            with pg_connection(self._database_url, tenant_id=clean) as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE messaging_logs
                    SET recipient_phone = '[ERASED]', updated_at = NOW()
                    WHERE client_id = %s AND regexp_replace(recipient_phone, '\\D', '', 'g') LIKE %s
                    """,
                    (clean, f"%{norm}"),
                )
                total += cur.rowcount or 0
                cur.execute(
                    "DELETE FROM messaging_opt_outs WHERE client_id = %s AND normalized_phone = %s",
                    (clean, norm),
                )
                total += cur.rowcount or 0
                conn.commit()
            return total
        with self._sqlite_conn() as conn:
            rows = conn.execute(
                "SELECT id, recipient_phone FROM messaging_logs WHERE client_id = ?",
                (clean,),
            ).fetchall()
            matched_ids = [r["id"] for r in rows if normalize_did(str(r["recipient_phone"])) == norm]
            for mid in matched_ids:
                conn.execute(
                    "UPDATE messaging_logs SET recipient_phone = '[ERASED]', updated_at = ? WHERE id = ?",
                    (datetime.now(UTC).isoformat(), mid),
                )
                total += 1
            cur = conn.execute(
                "DELETE FROM messaging_opt_outs WHERE client_id = ? AND normalized_phone = ?",
                (clean, norm),
            )
            total += cur.rowcount or 0
            conn.commit()
        return total
