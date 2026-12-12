"""Authentication, multi-tenant memberships, sessions, and team invites storage."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from psycopg.rows import dict_row

from ireceptionist.integrations.pg_pool import pg_connection, pg_pipeline

ClientRole = Literal["client_owner", "client_manager", "rm_coordinator", "viewer"]
GlobalRole = Literal["superadmin", "user"]

_SQLITE_AUTH_DDL = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL DEFAULT '',
    full_name TEXT NOT NULL,
    phone TEXT NOT NULL DEFAULT '',
    google_sub TEXT UNIQUE,
    global_role TEXT NOT NULL DEFAULT 'user',
    is_active INTEGER NOT NULL DEFAULT 1,
    email_verified_at TEXT,
    phone_verified_at TEXT,
    failed_login_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS client_memberships (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    client_id TEXT NOT NULL,
    role TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (user_id, client_id)
);
CREATE TABLE IF NOT EXISTS user_sessions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked_at TEXT,
    user_agent TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS team_invites (
    token TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    email TEXT NOT NULL,
    role TEXT NOT NULL,
    invited_by_user_id TEXT,
    expires_at TEXT NOT NULL,
    accepted_at TEXT,
    revoked_at TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS password_reset_tokens (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS email_verification_tokens (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mobile_verification_otps (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    phone TEXT NOT NULL,
    otp_hash TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    expires_at TEXT NOT NULL,
    verified_at TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS branches (
    id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    name TEXT NOT NULL,
    city TEXT NOT NULL DEFAULT '',
    timezone TEXT NOT NULL DEFAULT 'Asia/Kolkata',
    telephony_did TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    UNIQUE (client_id, name)
);
CREATE TABLE IF NOT EXISTS departments (
    id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    branch_id TEXT,
    name TEXT NOT NULL,
    escalation_phone TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE (client_id, name)
);
CREATE TABLE IF NOT EXISTS security_audit_logs (
    id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL DEFAULT '*',
    actor_user_id TEXT,
    event_type TEXT NOT NULL,
    ip_address TEXT NOT NULL DEFAULT '',
    detail_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
"""


def hash_password(password: str) -> str:
    """Hash a plaintext password using scrypt with a random 16-byte salt."""
    if not password:
        return ""
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1)
    return "scrypt$" + base64.b64encode(salt).decode("ascii") + "$" + base64.b64encode(digest).decode("ascii")


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored scrypt hash."""
    if not password or not stored_hash or not stored_hash.startswith("scrypt$"):
        return False
    try:
        _, salt_b64, digest_b64 = stored_hash.split("$", 2)
        salt = base64.b64decode(salt_b64.encode("ascii"))
        expected = base64.b64decode(digest_b64.encode("ascii"))
    except (ValueError, TypeError):
        return False
    actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1)
    return hmac.compare_digest(actual, expected)


def _hash_session_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    dt = datetime.fromisoformat(str(value))
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


@dataclass
class UserRecord:
    id: str
    email: str
    full_name: str
    phone: str = ""
    password_hash: str = ""
    google_sub: str | None = None
    global_role: GlobalRole = "user"
    is_active: bool = True
    email_verified_at: datetime | None = None
    phone_verified_at: datetime | None = None
    failed_login_attempts: int = 0
    locked_until: datetime | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class MembershipRecord:
    id: str
    user_id: str
    client_id: str
    role: ClientRole
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class SessionRecord:
    id: str
    user_id: str
    expires_at: datetime
    revoked_at: datetime | None = None
    user_agent: str = ""
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class InviteRecord:
    token: str
    client_id: str
    email: str
    role: ClientRole
    invited_by_user_id: str | None
    expires_at: datetime
    accepted_at: datetime | None = None
    revoked_at: datetime | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class BranchRecord:
    id: str
    client_id: str
    name: str
    city: str = ""
    timezone: str = "Asia/Kolkata"
    telephony_did: str = ""
    is_active: bool = True
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class DepartmentRecord:
    id: str
    client_id: str
    branch_id: str | None
    name: str
    escalation_phone: str = ""
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class SecurityAuditRecord:
    id: str
    client_id: str
    actor_user_id: str | None
    event_type: str
    ip_address: str = ""
    detail: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class AuthStorage:
    """Stores users, multi-tenant client memberships, sessions, and team invites."""

    def __init__(self, database_url: str = "", sqlite_path: str = "") -> None:
        self._database_url = database_url.strip()
        self._sqlite_path = "" if self._database_url else sqlite_path.strip()
        self._users: dict[str, UserRecord] = {}
        self._memberships: list[MembershipRecord] = []
        self._sessions: dict[str, SessionRecord] = {}
        self._invites: dict[str, InviteRecord] = {}
        self._reset_tokens: dict[str, dict[str, Any]] = {}
        self._verification_tokens: dict[str, dict[str, Any]] = {}
        self._mobile_otps: dict[str, list[dict[str, Any]]] = {}
        self._mobile_otp_lock = threading.Lock()
        self._branches: list[BranchRecord] = []
        self._departments: list[DepartmentRecord] = []
        self._audit_logs: list[SecurityAuditRecord] = []
        self._session_cache: dict[
            str, tuple[float, tuple[UserRecord, SessionRecord, list[MembershipRecord]]]
        ] = {}
        self._session_cache_lock = threading.Lock()
        self._session_cache_ttl = 15.0

    def _invalidate_session_cache(
        self,
        *,
        token_hash: str | None = None,
        user_id: str | None = None,
        client_id: str | None = None,
    ) -> None:
        with self._session_cache_lock:
            if token_hash is not None:
                self._session_cache.pop(token_hash, None)
            if user_id is not None:
                stale = [
                    k for k, (_, (u, _, _)) in self._session_cache.items() if u.id == user_id
                ]
                for k in stale:
                    self._session_cache.pop(k, None)
            if client_id is not None:
                stale = [
                    k
                    for k, (_, (_, _, mems)) in self._session_cache.items()
                    if any(m.client_id == client_id for m in mems)
                ]
                for k in stale:
                    self._session_cache.pop(k, None)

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
        conn.executescript(_SQLITE_AUTH_DDL)
        for stmt in (
            "ALTER TABLE users ADD COLUMN email_verified_at TEXT",
            "ALTER TABLE users ADD COLUMN phone_verified_at TEXT",
            "ALTER TABLE users ADD COLUMN failed_login_attempts INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE users ADD COLUMN locked_until TEXT",
            "ALTER TABLE team_invites ADD COLUMN revoked_at TEXT",
        ):
            try:
                conn.execute(stmt)
            except sqlite3.OperationalError:
                pass
        return conn

    @staticmethod
    def _row_to_user(r: Any, *, is_sqlite: bool = False) -> UserRecord:
        keys = set(r.keys()) if hasattr(r, "keys") else set()
        verified_raw = r["email_verified_at"] if "email_verified_at" in keys else None
        phone_verified_raw = r["phone_verified_at"] if "phone_verified_at" in keys else None
        failed_raw = r["failed_login_attempts"] if "failed_login_attempts" in keys else 0
        locked_raw = r["locked_until"] if "locked_until" in keys else None
        return UserRecord(
            id=r["id"] if is_sqlite else str(r["id"]),
            email=r["email"],
            password_hash=r["password_hash"] or "",
            full_name=r["full_name"],
            phone=r["phone"] or "",
            google_sub=r["google_sub"],
            global_role=r["global_role"],
            is_active=bool(r["is_active"]) if is_sqlite else r["is_active"],
            email_verified_at=_parse_dt(verified_raw) if verified_raw else None,
            phone_verified_at=_parse_dt(phone_verified_raw) if phone_verified_raw else None,
            failed_login_attempts=int(failed_raw or 0),
            locked_until=_parse_dt(locked_raw) if locked_raw else None,
            created_at=_parse_dt(r["created_at"]),
        )

    @staticmethod
    def _row_to_membership(r: Any, *, is_sqlite: bool = False) -> MembershipRecord:
        return MembershipRecord(
            id=r["id"] if is_sqlite else str(r["id"]),
            user_id=r["user_id"] if is_sqlite else str(r["user_id"]),
            client_id=r["client_id"],
            role=r["role"],
            created_at=_parse_dt(r["created_at"]),
        )

    @staticmethod
    def _row_to_session(r: Any, *, is_sqlite: bool = False) -> SessionRecord:
        return SessionRecord(
            id=r["id"],
            user_id=r["user_id"] if is_sqlite else str(r["user_id"]),
            expires_at=_parse_dt(r["expires_at"]),
            revoked_at=_parse_dt(r["revoked_at"]) if r["revoked_at"] else None,
            user_agent=r["user_agent"] or "",
            created_at=_parse_dt(r["created_at"]),
        )

    @staticmethod
    def _row_to_invite(r: Any, *, is_sqlite: bool = False) -> InviteRecord:
        keys = set(r.keys()) if hasattr(r, "keys") else set()
        revoked_raw = r["revoked_at"] if "revoked_at" in keys else None
        return InviteRecord(
            token=r["token"],
            client_id=r["client_id"],
            email=r["email"],
            role=r["role"],
            invited_by_user_id=(
                r["invited_by_user_id"]
                if is_sqlite
                else (str(r["invited_by_user_id"]) if r["invited_by_user_id"] else None)
            ),
            expires_at=_parse_dt(r["expires_at"]),
            accepted_at=_parse_dt(r["accepted_at"]) if r["accepted_at"] else None,
            revoked_at=_parse_dt(revoked_raw) if revoked_raw else None,
            created_at=_parse_dt(r["created_at"]),
        )

    def create_user(
        self,
        *,
        email: str,
        password: str = "",
        full_name: str,
        phone: str = "",
        global_role: GlobalRole = "user",
        google_sub: str | None = None,
        phone_verified: bool = False,
    ) -> UserRecord:
        norm_email = email.strip().lower()
        pw_hash = hash_password(password) if password else ""
        now = datetime.now(UTC)
        pv_at = now if phone_verified else None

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
                    INSERT INTO users (email, password_hash, full_name, phone, google_sub, global_role, phone_verified_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    RETURNING *
                    """,
                    (norm_email, pw_hash, full_name.strip(), phone.strip(), google_sub, global_role, pv_at),
                )
                row = cur.fetchone()
                conn.commit()
                return self._row_to_user(row)

        if self.is_sqlite_enabled:
            uid = str(uuid4())
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO users (id, email, password_hash, full_name, phone, google_sub, global_role, is_active, phone_verified_at, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                    """,
                    (
                        uid,
                        norm_email,
                        pw_hash,
                        full_name.strip(),
                        phone.strip(),
                        google_sub,
                        global_role,
                        pv_at.isoformat() if pv_at else None,
                        now.isoformat(),
                    ),
                )
                conn.commit()
            return UserRecord(
                id=uid,
                email=norm_email,
                password_hash=pw_hash,
                full_name=full_name.strip(),
                phone=phone.strip(),
                google_sub=google_sub,
                global_role=global_role,
                phone_verified_at=pv_at,
                created_at=now,
            )

        if any(u.email == norm_email for u in self._users.values()):
            raise ValueError(f"Email {norm_email} is already registered.")
        uid = str(uuid4())
        rec = UserRecord(
            id=uid,
            email=norm_email,
            password_hash=pw_hash,
            full_name=full_name.strip(),
            phone=phone.strip(),
            google_sub=google_sub,
            global_role=global_role,
            phone_verified_at=pv_at,
            created_at=now,
        )
        self._users[uid] = rec
        return rec

    def get_user_by_email(self, email: str) -> UserRecord | None:
        norm_email = email.strip().lower()
        if self.is_postgres_enabled:
            with (
                pg_connection(
                    self._database_url,
                    row_factory=dict_row,
                    tenant_id="*",
                ) as conn,
                conn.cursor() as cur,
            ):
                cur.execute("SELECT * FROM users WHERE email = %s", (norm_email,))
                r = cur.fetchone()
                return self._row_to_user(r) if r else None
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                r = conn.execute("SELECT * FROM users WHERE email = ?", (norm_email,)).fetchone()
                return self._row_to_user(r, is_sqlite=True) if r else None
        return next((u for u in self._users.values() if u.email == norm_email), None)

    def get_user_by_id(self, user_id: str) -> UserRecord | None:
        if self.is_postgres_enabled:
            with (
                pg_connection(
                    self._database_url,
                    row_factory=dict_row,
                    tenant_id="*",
                ) as conn,
                conn.cursor() as cur,
            ):
                cur.execute("SELECT * FROM users WHERE id = %s::uuid", (user_id,))
                r = cur.fetchone()
                return self._row_to_user(r) if r else None
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                r = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
                return self._row_to_user(r, is_sqlite=True) if r else None
        return self._users.get(user_id)

    def link_google_sub(self, user_id: str, google_sub: str) -> bool:
        if not google_sub:
            return False
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id="*") as conn, conn.cursor() as cur:
                cur.execute(
                    "UPDATE users SET google_sub = %s WHERE id = %s::uuid AND google_sub IS NULL",
                    (google_sub, user_id),
                )
                linked = cur.rowcount == 1
                conn.commit()
            self._invalidate_session_cache(user_id=user_id)
            return linked
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                linked = conn.execute(
                    "UPDATE users SET google_sub = ? WHERE id = ? AND google_sub IS NULL",
                    (google_sub, user_id),
                ).rowcount == 1
                conn.commit()
            self._invalidate_session_cache(user_id=user_id)
            return linked
        user = self._users.get(user_id)
        if user is None or user.google_sub is not None:
            return False
        user.google_sub = google_sub
        self._invalidate_session_cache(user_id=user_id)
        return True

    def update_user_profile(self, user_id: str, *, full_name: str | None = None) -> UserRecord | None:
        if full_name is None:
            return self.get_user_by_id(user_id)
        new_name = full_name.strip()
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id="*") as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    "UPDATE users SET full_name = %s WHERE id = %s::uuid RETURNING *",
                    (new_name, user_id),
                )
                row = cur.fetchone()
                conn.commit()
            self._invalidate_session_cache(user_id=user_id)
            return self._row_to_user(row) if row else None
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute("UPDATE users SET full_name = ? WHERE id = ?", (new_name, user_id))
                conn.commit()
            self._invalidate_session_cache(user_id=user_id)
            return self.get_user_by_id(user_id)
        user = self.get_user_by_id(user_id)
        if user is not None:
            user.full_name = new_name
            self._invalidate_session_cache(user_id=user_id)
        return user

    def update_password(self, user_id: str, new_password: str) -> bool:
        pw_hash = hash_password(new_password)
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id="*") as conn, conn.cursor() as cur:
                cur.execute("UPDATE users SET password_hash = %s WHERE id = %s::uuid", (pw_hash, user_id))
                conn.commit()
                self._invalidate_session_cache(user_id=user_id)
                return cur.rowcount > 0
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                cur = conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (pw_hash, user_id))
                conn.commit()
                self._invalidate_session_cache(user_id=user_id)
                return cur.rowcount > 0
        if user_id in self._users:
            self._users[user_id].password_hash = pw_hash
            self._invalidate_session_cache(user_id=user_id)
            return True
        return False

    def upsert_membership(
        self, *, user_id: str, client_id: str, role: ClientRole, preserve_existing_role: bool = False
    ) -> MembershipRecord:
        now = datetime.now(UTC)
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
                    INSERT INTO client_memberships (user_id, client_id, role)
                    VALUES (%s::uuid, %s, %s)
                    ON CONFLICT (user_id, client_id) DO UPDATE SET role =
                        CASE WHEN %s THEN client_memberships.role ELSE EXCLUDED.role END
                    RETURNING *
                    """,
                    (user_id, client_id, role, preserve_existing_role),
                )
                r = cur.fetchone()
                conn.commit()
                self._invalidate_session_cache(user_id=user_id)
                return self._row_to_membership(r)
        if self.is_sqlite_enabled:
            mid = str(uuid4())
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO client_memberships (id, user_id, client_id, role, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(user_id, client_id) DO UPDATE SET role =
                        CASE WHEN ? THEN client_memberships.role ELSE excluded.role END
                    """,
                    (mid, user_id, client_id, role, now.isoformat(), preserve_existing_role),
                )
                conn.commit()
                r = conn.execute(
                    "SELECT * FROM client_memberships WHERE user_id = ? AND client_id = ?",
                    (user_id, client_id),
                ).fetchone()
                self._invalidate_session_cache(user_id=user_id)
                return self._row_to_membership(r, is_sqlite=True)
        for m in self._memberships:
            if m.user_id == user_id and m.client_id == client_id:
                if not preserve_existing_role:
                    m.role = role
                    self._invalidate_session_cache(user_id=user_id)
                return m
        rec = MembershipRecord(id=str(uuid4()), user_id=user_id, client_id=client_id, role=role, created_at=now)
        self._memberships.append(rec)
        self._invalidate_session_cache(user_id=user_id)
        return rec

    def list_memberships_for_user(self, user_id: str) -> list[MembershipRecord]:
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
                    "SELECT * FROM client_memberships WHERE user_id = %s::uuid ORDER BY created_at ASC",
                    (user_id,),
                )
                return [self._row_to_membership(r) for r in cur.fetchall()]
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                rows = conn.execute(
                    "SELECT * FROM client_memberships WHERE user_id = ? ORDER BY created_at ASC",
                    (user_id,),
                ).fetchall()
                return [self._row_to_membership(r, is_sqlite=True) for r in rows]
        return [m for m in self._memberships if m.user_id == user_id]

    def list_members_for_client(self, client_id: str) -> list[dict[str, Any]]:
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
                    SELECT m.id, m.role, m.created_at, u.id AS user_id, u.email, u.full_name, u.phone
                    FROM client_memberships m
                    JOIN users u ON u.id = m.user_id
                    WHERE m.client_id = %s
                    ORDER BY m.created_at ASC
                    """,
                    (client_id,),
                )
                return [
                    {
                        "id": str(r["id"]),
                        "user_id": str(r["user_id"]),
                        "email": r["email"],
                        "full_name": r["full_name"],
                        "phone": r["phone"] or "",
                        "role": r["role"],
                        "created_at": _parse_dt(r["created_at"]).isoformat(),
                    }
                    for r in cur.fetchall()
                ]
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                rows = conn.execute(
                    """
                    SELECT m.id, m.role, m.created_at, u.id AS user_id, u.email, u.full_name, u.phone
                    FROM client_memberships m
                    JOIN users u ON u.id = m.user_id
                    WHERE m.client_id = ?
                    ORDER BY m.created_at ASC
                    """,
                    (client_id,),
                ).fetchall()
                return [dict(r) for r in rows]
        out: list[dict[str, Any]] = []
        for m in self._memberships:
            if m.client_id != client_id:
                continue
            u = self._users.get(m.user_id)
            if u:
                out.append(
                    {
                        "id": m.id,
                        "user_id": u.id,
                        "email": u.email,
                        "full_name": u.full_name,
                        "phone": u.phone,
                        "role": m.role,
                        "created_at": m.created_at.isoformat(),
                    }
                )
        return out

    def create_session(
        self, *, user_id: str, ttl_hours: int = 168, user_agent: str = ""
    ) -> tuple[str, SessionRecord]:
        raw_token = secrets.token_urlsafe(32)
        token_hash = _hash_session_token(raw_token)
        now = datetime.now(UTC)
        expires = now + timedelta(hours=ttl_hours)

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
                    INSERT INTO user_sessions (id, user_id, expires_at, user_agent)
                    VALUES (%s, %s::uuid, %s, %s)
                    RETURNING *
                    """,
                    (token_hash, user_id, expires, user_agent[:240]),
                )
                r = cur.fetchone()
                conn.commit()
                return raw_token, self._row_to_session(r)

        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO user_sessions (id, user_id, expires_at, user_agent, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (token_hash, user_id, expires.isoformat(), user_agent[:240], now.isoformat()),
                )
                conn.commit()
            return raw_token, SessionRecord(
                id=token_hash, user_id=user_id, expires_at=expires, user_agent=user_agent[:240], created_at=now
            )

        rec = SessionRecord(
            id=token_hash, user_id=user_id, expires_at=expires, user_agent=user_agent[:240], created_at=now
        )
        self._sessions[token_hash] = rec
        return raw_token, rec

    def get_session_context(
        self, raw_token: str
    ) -> tuple[UserRecord, SessionRecord, list[MembershipRecord]] | None:
        if not raw_token:
            return None
        token_hash = _hash_session_token(raw_token)
        now_mono = time.monotonic()
        now_utc = datetime.now(UTC)

        with self._session_cache_lock:
            cached = self._session_cache.get(token_hash)
            if cached is not None:
                expires_mono, payload = cached
                if now_mono < expires_mono and payload[1].expires_at > now_utc:
                    return payload
                self._session_cache.pop(token_hash, None)

        session: SessionRecord | None = None
        user: UserRecord | None = None
        memberships: list[MembershipRecord] = []

        if self.is_postgres_enabled:
            with pg_pipeline(
                self._database_url,
                row_factory=dict_row,
                tenant_id="*",
            ) as conn:
                q_sess_user = conn.execute(
                    """
                    SELECT
                        s.id AS s_id,
                        s.user_id AS s_user_id,
                        s.expires_at AS s_expires_at,
                        s.revoked_at AS s_revoked_at,
                        s.user_agent AS s_user_agent,
                        s.created_at AS s_created_at,
                        u.*
                    FROM user_sessions s
                    JOIN users u ON u.id = s.user_id
                    WHERE s.id = %s
                    """,
                    (token_hash,),
                )
                q_mems = conn.execute(
                    """
                    SELECT m.*
                    FROM client_memberships m
                    JOIN user_sessions s ON s.user_id = m.user_id
                    WHERE s.id = %s
                    ORDER BY m.created_at ASC
                    """,
                    (token_hash,),
                )
            r = q_sess_user.fetchone()
            if not r:
                return None
            session = SessionRecord(
                id=r["s_id"],
                user_id=str(r["s_user_id"]),
                expires_at=_parse_dt(r["s_expires_at"]),
                revoked_at=_parse_dt(r["s_revoked_at"]) if r["s_revoked_at"] else None,
                user_agent=r["s_user_agent"] or "",
                created_at=_parse_dt(r["s_created_at"]),
            )
            if session.revoked_at is not None or session.expires_at <= now_utc:
                return None
            user = self._row_to_user(r)
            if not user.is_active:
                return None
            memberships = [self._row_to_membership(mr) for mr in q_mems.fetchall()]
        else:
            if self.is_sqlite_enabled:
                with self._sqlite_conn() as conn:
                    r = conn.execute("SELECT * FROM user_sessions WHERE id = ?", (token_hash,)).fetchone()
                    session = self._row_to_session(r, is_sqlite=True) if r else None
            else:
                session = self._sessions.get(token_hash)

            if session is None or session.revoked_at is not None:
                return None
            if session.expires_at <= now_utc:
                return None

            user = self.get_user_by_id(session.user_id)
            if user is None or not user.is_active:
                return None
            memberships = self.list_memberships_for_user(user.id)

        result = (user, session, memberships)
        with self._session_cache_lock:
            if len(self._session_cache) >= 512:
                self._session_cache.clear()
            self._session_cache[token_hash] = (now_mono + self._session_cache_ttl, result)
        return result

    def revoke_session(self, raw_token: str) -> None:
        if not raw_token:
            return
        token_hash = _hash_session_token(raw_token)
        self._invalidate_session_cache(token_hash=token_hash)
        now = datetime.now(UTC)
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id="*") as conn, conn.cursor() as cur:
                cur.execute("UPDATE user_sessions SET revoked_at = %s WHERE id = %s", (now, token_hash))
                conn.commit()
            return
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    "UPDATE user_sessions SET revoked_at = ? WHERE id = ?",
                    (now.isoformat(), token_hash),
                )
                conn.commit()
            return
        if token_hash in self._sessions:
            self._sessions[token_hash].revoked_at = now

    def revoke_all_user_sessions(self, user_id: str) -> None:
        self._invalidate_session_cache(user_id=user_id)
        now = datetime.now(UTC)
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id="*") as conn, conn.cursor() as cur:
                cur.execute(
                    "UPDATE user_sessions SET revoked_at = %s WHERE user_id = %s::uuid AND revoked_at IS NULL",
                    (now, user_id),
                )
                conn.commit()
            return
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    "UPDATE user_sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL",
                    (now.isoformat(), user_id),
                )
                conn.commit()
            return
        for s in self._sessions.values():
            if s.user_id == user_id and s.revoked_at is None:
                s.revoked_at = now

    def create_invite(
        self,
        *,
        client_id: str,
        email: str,
        role: ClientRole,
        invited_by_user_id: str | None = None,
    ) -> InviteRecord:
        token = secrets.token_urlsafe(24)
        now = datetime.now(UTC)
        expires = now + timedelta(days=7)
        norm_email = email.strip().lower()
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
                    INSERT INTO team_invites (token, client_id, email, role, invited_by_user_id, expires_at)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING *
                    """,
                    (token, client_id, norm_email, role, invited_by_user_id, expires),
                )
                r = cur.fetchone()
                conn.commit()
                return self._row_to_invite(r)
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO team_invites (token, client_id, email, role, invited_by_user_id, expires_at, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (token, client_id, norm_email, role, invited_by_user_id, expires.isoformat(), now.isoformat()),
                )
                conn.commit()
        rec = InviteRecord(
            token=token,
            client_id=client_id,
            email=norm_email,
            role=role,
            invited_by_user_id=invited_by_user_id,
            expires_at=expires,
            created_at=now,
        )
        if not self.is_postgres_enabled and not self.is_sqlite_enabled:
            self._invites[token] = rec
        return rec

    def get_invite(self, token: str) -> InviteRecord | None:
        if self.is_postgres_enabled:
            with (
                pg_connection(
                    self._database_url,
                    row_factory=dict_row,
                    tenant_id="*",
                ) as conn,
                conn.cursor() as cur,
            ):
                cur.execute("SELECT * FROM team_invites WHERE token = %s", (token,))
                r = cur.fetchone()
                return self._row_to_invite(r) if r else None
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                r = conn.execute("SELECT * FROM team_invites WHERE token = ?", (token,)).fetchone()
                return self._row_to_invite(r, is_sqlite=True) if r else None
        return self._invites.get(token)

    def mark_invite_accepted(self, token: str) -> bool:
        now = datetime.now(UTC)
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id="*") as conn, conn.cursor() as cur:
                cur.execute(
                    "UPDATE team_invites SET accepted_at = %s WHERE token = %s AND accepted_at IS NULL AND revoked_at IS NULL",
                    (now, token),
                )
                updated = (cur.rowcount or 0) > 0
                conn.commit()
                return updated
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                cur = conn.execute(
                    "UPDATE team_invites SET accepted_at = ? WHERE token = ? AND accepted_at IS NULL AND revoked_at IS NULL",
                    (now.isoformat(), token),
                )
                conn.commit()
                return (cur.rowcount or 0) > 0
        inv = self._invites.get(token)
        if inv is None or inv.accepted_at is not None or inv.revoked_at is not None:
            return False
        inv.accepted_at = now
        return True

    def ensure_bootstrap_superadmin(self, email: str, password: str) -> UserRecord | None:
        if not email.strip() or not password:
            return None
        existing = self.get_user_by_email(email)
        if existing is not None:
            return existing
        return self.create_user(
            email=email,
            password=password,
            full_name="Platform Superadmin",
            global_role="superadmin",
        )

    def create_password_reset_token(
        self, email: str, *, ttl_minutes: int = 30
    ) -> tuple[str, UserRecord] | None:
        """Create a single-use password reset token if a matching active user exists."""
        user = self.get_user_by_email(email)
        if user is None or not user.is_active:
            return None
        raw_token = secrets.token_urlsafe(32)
        token_hash = _hash_session_token(raw_token)
        now = datetime.now(UTC)
        expires_at = now + timedelta(minutes=ttl_minutes)
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id="*") as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO password_reset_tokens (token_hash, user_id, expires_at, created_at)
                    VALUES (%s, %s::uuid, %s, %s)
                    """,
                    (token_hash, user.id, expires_at, now),
                )
                conn.commit()
        elif self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO password_reset_tokens (token_hash, user_id, expires_at, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (token_hash, user.id, expires_at.isoformat(), now.isoformat()),
                )
                conn.commit()
        else:
            self._reset_tokens[token_hash] = {
                "token_hash": token_hash,
                "user_id": user.id,
                "expires_at": expires_at,
                "used_at": None,
                "created_at": now,
            }
        return raw_token, user

    def consume_password_reset_token(self, raw_token: str, new_password: str) -> bool:
        """Validate a single-use reset token, update the password, and revoke active sessions."""
        if not raw_token or not new_password:
            return False
        token_hash = _hash_session_token(raw_token.strip())
        now = datetime.now(UTC)
        user_id: str | None = None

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
                    UPDATE password_reset_tokens
                    SET used_at = %s
                    WHERE token_hash = %s AND used_at IS NULL AND expires_at > %s
                    RETURNING user_id
                    """,
                    (now, token_hash, now),
                )
                row = cur.fetchone()
                conn.commit()
                if row:
                    user_id = str(row["user_id"])
        elif self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                row = conn.execute(
                    "SELECT user_id, expires_at, used_at FROM password_reset_tokens WHERE token_hash = ?",
                    (token_hash,),
                ).fetchone()
                if row and row["used_at"] is None and _parse_dt(row["expires_at"]) > now:
                    conn.execute(
                        "UPDATE password_reset_tokens SET used_at = ? WHERE token_hash = ? AND used_at IS NULL",
                        (now.isoformat(), token_hash),
                    )
                    conn.commit()
                    user_id = str(row["user_id"])
        else:
            rec = self._reset_tokens.get(token_hash)
            if rec and rec["used_at"] is None and rec["expires_at"] > now:
                rec["used_at"] = now
                user_id = str(rec["user_id"])

        if not user_id:
            return False
        self.update_password(user_id, new_password)
        self.reset_failed_logins(user_id)
        self.revoke_all_user_sessions(user_id)
        return True

    def record_failed_login(
        self,
        user_id: str,
        *,
        max_attempts: int = 5,
        lockout_minutes: int = 15,
    ) -> tuple[int, datetime | None]:
        """Increment failed login attempts and lock the account when threshold is reached."""
        now = datetime.now(UTC)
        lock_target = now + timedelta(minutes=lockout_minutes)
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id="*") as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    UPDATE users
                    SET failed_login_attempts = failed_login_attempts + 1,
                        locked_until = CASE
                            WHEN failed_login_attempts + 1 >= %s THEN %s
                            ELSE locked_until
                        END
                    WHERE id = %s::uuid
                    RETURNING failed_login_attempts, locked_until
                    """,
                    (max_attempts, lock_target, user_id),
                )
                row = cur.fetchone()
                conn.commit()
                if not row:
                    return 0, None
                return int(row["failed_login_attempts"]), (
                    _parse_dt(row["locked_until"]) if row["locked_until"] else None
                )
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                row = conn.execute(
                    "SELECT failed_login_attempts, locked_until FROM users WHERE id = ?",
                    (user_id,),
                ).fetchone()
                if not row:
                    return 0, None
                attempts = int(row["failed_login_attempts"] or 0) + 1
                locked = lock_target if attempts >= max_attempts else (
                    _parse_dt(row["locked_until"]) if row["locked_until"] else None
                )
                conn.execute(
                    "UPDATE users SET failed_login_attempts = ?, locked_until = ? WHERE id = ?",
                    (attempts, locked.isoformat() if locked else None, user_id),
                )
                conn.commit()
                return attempts, locked
        rec = self._users.get(user_id)
        if rec is None:
            return 0, None
        rec.failed_login_attempts += 1
        if rec.failed_login_attempts >= max_attempts:
            rec.locked_until = lock_target
        return rec.failed_login_attempts, rec.locked_until

    def reset_failed_logins(self, user_id: str) -> None:
        """Clear failed login counter and temporary lockout after a valid sign-in."""
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id="*") as conn, conn.cursor() as cur:
                cur.execute(
                    "UPDATE users SET failed_login_attempts = 0, locked_until = NULL WHERE id = %s::uuid",
                    (user_id,),
                )
                conn.commit()
            return
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    "UPDATE users SET failed_login_attempts = 0, locked_until = NULL WHERE id = ?",
                    (user_id,),
                )
                conn.commit()
            return
        if user_id in self._users:
            self._users[user_id].failed_login_attempts = 0
            self._users[user_id].locked_until = None

    def mark_email_verified(self, user_id: str) -> None:
        now = datetime.now(UTC)
        self._invalidate_session_cache(user_id=user_id)
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id="*") as conn, conn.cursor() as cur:
                cur.execute(
                    "UPDATE users SET email_verified_at = COALESCE(email_verified_at, %s) WHERE id = %s::uuid",
                    (now, user_id),
                )
                conn.commit()
            return
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    "UPDATE users SET email_verified_at = COALESCE(email_verified_at, ?) WHERE id = ?",
                    (now.isoformat(), user_id),
                )
                conn.commit()
            return
        if user_id in self._users and self._users[user_id].email_verified_at is None:
            self._users[user_id].email_verified_at = now

    def create_email_verification_token(self, user_id: str, *, ttl_hours: int = 24) -> str:
        raw_token = secrets.token_urlsafe(32)
        token_hash = _hash_session_token(raw_token)
        now = datetime.now(UTC)
        expires_at = now + timedelta(hours=ttl_hours)
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id="*") as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO email_verification_tokens (token_hash, user_id, expires_at, created_at)
                    VALUES (%s, %s::uuid, %s, %s)
                    """,
                    (token_hash, user_id, expires_at, now),
                )
                conn.commit()
        elif self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO email_verification_tokens (token_hash, user_id, expires_at, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (token_hash, user_id, expires_at.isoformat(), now.isoformat()),
                )
                conn.commit()
        else:
            self._verification_tokens[token_hash] = {
                "user_id": user_id,
                "expires_at": expires_at,
                "used_at": None,
            }
        return raw_token

    def verify_email_token(self, raw_token: str) -> UserRecord | None:
        if not raw_token:
            return None
        token_hash = _hash_session_token(raw_token.strip())
        now = datetime.now(UTC)
        user_id: str | None = None
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id="*") as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    UPDATE email_verification_tokens
                    SET used_at = %s
                    WHERE token_hash = %s AND used_at IS NULL AND expires_at > %s
                    RETURNING user_id
                    """,
                    (now, token_hash, now),
                )
                row = cur.fetchone()
                conn.commit()
                if row:
                    user_id = str(row["user_id"])
        elif self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                row = conn.execute(
                    "SELECT user_id, expires_at, used_at FROM email_verification_tokens WHERE token_hash = ?",
                    (token_hash,),
                ).fetchone()
                if row and row["used_at"] is None and _parse_dt(row["expires_at"]) > now:
                    conn.execute(
                        "UPDATE email_verification_tokens SET used_at = ? WHERE token_hash = ? AND used_at IS NULL",
                        (now.isoformat(), token_hash),
                    )
                    conn.commit()
                    user_id = str(row["user_id"])
        else:
            rec = self._verification_tokens.get(token_hash)
            if rec and rec["used_at"] is None and rec["expires_at"] > now:
                rec["used_at"] = now
                user_id = str(rec["user_id"])

        if not user_id:
            return None
        self.mark_email_verified(user_id)
        return self.get_user_by_id(user_id)

    def create_mobile_otp(
        self,
        user_id: str,
        phone: str,
        *,
        ttl_minutes: int = 10,
    ) -> str:
        """Create and persist a 6-digit single-use SMS OTP challenge for `user_id`."""
        raw_otp = f"{secrets.randbelow(900000) + 100000}"
        otp_hash = _hash_session_token(f"{user_id}:{phone.strip()}:{raw_otp}")
        otp_id = str(uuid4())
        now = datetime.now(UTC)
        expires_at = now + timedelta(minutes=ttl_minutes)
        clean_phone = phone.strip()

        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id="*") as conn, conn.cursor() as cur:
                cur.execute(
                    "SELECT id FROM users WHERE id = %s::uuid FOR UPDATE",
                    (user_id,),
                )
                cur.execute(
                    """
                    INSERT INTO mobile_verification_otps (id, user_id, phone, otp_hash, attempts, expires_at, created_at)
                    VALUES (%s::uuid, %s::uuid, %s, %s, 0, %s, %s)
                    """,
                    (otp_id, user_id, clean_phone, otp_hash, expires_at, now),
                )
                conn.commit()
        elif self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute(
                    """
                    INSERT INTO mobile_verification_otps (id, user_id, phone, otp_hash, attempts, expires_at, created_at)
                    VALUES (?, ?, ?, ?, 0, ?, ?)
                    """,
                    (otp_id, user_id, clean_phone, otp_hash, expires_at.isoformat(), now.isoformat()),
                )
                conn.commit()
        else:
            with self._mobile_otp_lock:
                self._mobile_otps.setdefault(user_id, []).append(
                    {
                        "id": otp_id,
                        "phone": clean_phone,
                        "otp_hash": otp_hash,
                        "attempts": 0,
                        "expires_at": expires_at,
                        "verified_at": None,
                    }
                )
        return raw_otp

    def verify_mobile_otp(
        self,
        user_id: str,
        otp: str,
        *,
        max_attempts: int = 5,
        expected_phone: str | None = None,
    ) -> UserRecord | None:
        """Consume the latest challenge and commit its phone and verification timestamp together."""
        user = self.get_user_by_id(user_id)
        if user is None:
            return None
        cleaned_otp = otp.strip()
        if not cleaned_otp:
            return None
        now = datetime.now(UTC)

        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id="*") as conn,
                conn.cursor() as cur,
            ):
                cur.execute("SELECT id FROM users WHERE id = %s::uuid FOR UPDATE", (user_id,))
                cur.execute(
                    """
                    SELECT * FROM mobile_verification_otps
                    WHERE user_id = %s::uuid
                    ORDER BY created_at DESC, id DESC LIMIT 1
                    """,
                    (user_id,),
                )
                row = cur.fetchone()
                if (
                    not row
                    or row["verified_at"] is not None
                    or _parse_dt(row["expires_at"]) <= datetime.now(UTC)
                    or int(row["attempts"]) >= max_attempts
                    or (expected_phone is not None and row["phone"] != expected_phone)
                ):
                    return None
                expected_hash = _hash_session_token(f"{user_id}:{row['phone']}:{cleaned_otp}")
                if not hmac.compare_digest(expected_hash, str(row["otp_hash"])):
                    cur.execute(
                        "UPDATE mobile_verification_otps SET attempts = attempts + 1 WHERE id = %s::uuid",
                        (str(row["id"]),),
                    )
                    conn.commit()
                    return None
                cur.execute(
                    "UPDATE mobile_verification_otps SET verified_at = %s WHERE id = %s::uuid",
                    (now, str(row["id"])),
                )
                cur.execute(
                    "UPDATE users SET phone = %s, phone_verified_at = %s WHERE id = %s::uuid RETURNING *",
                    (row["phone"], now, user_id),
                )
                updated_user = cur.fetchone()
                conn.commit()
                self._invalidate_session_cache(user_id=user_id)
                return self._row_to_user(updated_user) if updated_user else None

        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    """
                    SELECT * FROM mobile_verification_otps
                    WHERE user_id = ?
                    ORDER BY created_at DESC, rowid DESC LIMIT 1
                    """,
                    (user_id,),
                ).fetchone()
                if (
                    not row
                    or row["verified_at"] is not None
                    or _parse_dt(row["expires_at"]) <= datetime.now(UTC)
                    or int(row["attempts"]) >= max_attempts
                    or (expected_phone is not None and row["phone"] != expected_phone)
                ):
                    return None
                expected_hash = _hash_session_token(f"{user_id}:{row['phone']}:{cleaned_otp}")
                if not hmac.compare_digest(expected_hash, str(row["otp_hash"])):
                    conn.execute(
                        "UPDATE mobile_verification_otps SET attempts = attempts + 1 WHERE id = ?",
                        (row["id"],),
                    )
                    conn.commit()
                    return None
                conn.execute(
                    "UPDATE mobile_verification_otps SET verified_at = ? WHERE id = ?",
                    (now.isoformat(), row["id"]),
                )
                conn.execute(
                    "UPDATE users SET phone = ?, phone_verified_at = ? WHERE id = ?",
                    (row["phone"], now.isoformat(), user_id),
                )
                conn.commit()
            self._invalidate_session_cache(user_id=user_id)
            return self.get_user_by_id(user_id)

        with self._mobile_otp_lock:
            challenges = self._mobile_otps.get(user_id, [])
            if not challenges:
                return None
            latest = challenges[-1]
            if (
                latest["verified_at"] is not None
                or latest["expires_at"] <= datetime.now(UTC)
                or latest["attempts"] >= max_attempts
                or (expected_phone is not None and latest["phone"] != expected_phone)
            ):
                return None
            expected_hash = _hash_session_token(f"{user_id}:{latest['phone']}:{cleaned_otp}")
            if not hmac.compare_digest(expected_hash, str(latest["otp_hash"])):
                latest["attempts"] += 1
                return None
            latest["verified_at"] = now
            user.phone = str(latest["phone"])
            user.phone_verified_at = now
        self._invalidate_session_cache(user_id=user_id)
        return user

    def update_member_role(
        self, client_id: str, membership_id: str, role: ClientRole
    ) -> MembershipRecord | None:
        self._invalidate_session_cache(client_id=client_id)
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    UPDATE client_memberships
                    SET role = %s
                    WHERE id = %s::uuid AND client_id = %s
                    RETURNING *
                    """,
                    (role, membership_id, client_id),
                )
                row = cur.fetchone()
                conn.commit()
                return self._row_to_membership(row) if row else None
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                cur = conn.execute(
                    "UPDATE client_memberships SET role = ? WHERE id = ? AND client_id = ?",
                    (role, membership_id, client_id),
                )
                conn.commit()
                if cur.rowcount == 0:
                    return None
                r = conn.execute("SELECT * FROM client_memberships WHERE id = ?", (membership_id,)).fetchone()
                return self._row_to_membership(r, is_sqlite=True) if r else None
        for m in self._memberships:
            if m.id == membership_id and m.client_id == client_id:
                m.role = role
                return m
        return None

    def remove_member(self, client_id: str, membership_id: str) -> bool:
        self._invalidate_session_cache(client_id=client_id)
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id=client_id) as conn, conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM client_memberships WHERE id = %s::uuid AND client_id = %s",
                    (membership_id, client_id),
                )
                conn.commit()
                return (cur.rowcount or 0) > 0
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                cur = conn.execute(
                    "DELETE FROM client_memberships WHERE id = ? AND client_id = ?",
                    (membership_id, client_id),
                )
                conn.commit()
                return cur.rowcount > 0
        before = len(self._memberships)
        self._memberships = [
            m for m in self._memberships if not (m.id == membership_id and m.client_id == client_id)
        ]
        return len(self._memberships) < before

    def delete_branch(self, client_id: str, branch_id: str) -> bool:
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id=client_id) as conn, conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM branches WHERE id = %s::uuid AND client_id = %s",
                    (branch_id, client_id),
                )
                conn.commit()
                return (cur.rowcount or 0) > 0
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                cur = conn.execute(
                    "DELETE FROM branches WHERE id = ? AND client_id = ?",
                    (branch_id, client_id),
                )
                conn.commit()
                return cur.rowcount > 0
        before = len(self._branches)
        self._branches = [b for b in self._branches if not (b.id == branch_id and b.client_id == client_id)]
        return len(self._branches) < before

    def delete_department(self, client_id: str, department_id: str) -> bool:
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id=client_id) as conn, conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM departments WHERE id = %s::uuid AND client_id = %s",
                    (department_id, client_id),
                )
                conn.commit()
                return (cur.rowcount or 0) > 0
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                cur = conn.execute(
                    "DELETE FROM departments WHERE id = ? AND client_id = ?",
                    (department_id, client_id),
                )
                conn.commit()
                return cur.rowcount > 0
        before = len(self._departments)
        self._departments = [
            d for d in self._departments if not (d.id == department_id and d.client_id == client_id)
        ]
        return len(self._departments) < before

    def list_invites_for_client(self, client_id: str) -> list[InviteRecord]:
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    "SELECT * FROM team_invites WHERE client_id = %s ORDER BY created_at DESC LIMIT 100",
                    (client_id,),
                )
                return [self._row_to_invite(r) for r in cur.fetchall()]
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                rows = conn.execute(
                    "SELECT * FROM team_invites WHERE client_id = ? ORDER BY created_at DESC LIMIT 100",
                    (client_id,),
                ).fetchall()
                return [self._row_to_invite(r, is_sqlite=True) for r in rows]
        items = [inv for inv in self._invites.values() if inv.client_id == client_id]
        return sorted(items, key=lambda i: i.created_at, reverse=True)

    def revoke_invite(self, client_id: str, token: str) -> bool:
        now = datetime.now(UTC)
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id=client_id) as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE team_invites
                    SET revoked_at = %s
                    WHERE client_id = %s AND token = %s AND accepted_at IS NULL AND revoked_at IS NULL
                    """,
                    (now, client_id, token),
                )
                conn.commit()
                return (cur.rowcount or 0) > 0
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                cur = conn.execute(
                    """
                    UPDATE team_invites
                    SET revoked_at = ?
                    WHERE client_id = ? AND token = ? AND accepted_at IS NULL AND revoked_at IS NULL
                    """,
                    (now.isoformat(), client_id, token),
                )
                conn.commit()
                return cur.rowcount > 0
        inv = self._invites.get(token)
        if inv and inv.client_id == client_id and inv.accepted_at is None and inv.revoked_at is None:
            inv.revoked_at = now
            return True
        return False

    def create_branch(
        self,
        *,
        client_id: str,
        name: str,
        city: str = "",
        timezone: str = "Asia/Kolkata",
        telephony_did: str = "",
    ) -> BranchRecord:
        bid = str(uuid4())
        now = datetime.now(UTC)
        clean_name = name.strip()
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    INSERT INTO branches (id, client_id, name, city, timezone, telephony_did, is_active, created_at)
                    VALUES (%s::uuid, %s, %s, %s, %s, %s, TRUE, %s)
                    RETURNING *
                    """,
                    (bid, client_id, clean_name, city.strip(), timezone.strip() or "Asia/Kolkata", telephony_did.strip(), now),
                )
                r = cur.fetchone()
                conn.commit()
                return BranchRecord(
                    id=str(r["id"]),
                    client_id=r["client_id"],
                    name=r["name"],
                    city=r["city"] or "",
                    timezone=r["timezone"],
                    telephony_did=r["telephony_did"] or "",
                    is_active=bool(r["is_active"]),
                    created_at=_parse_dt(r["created_at"]),
                )
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO branches (id, client_id, name, city, timezone, telephony_did, is_active, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, 1, ?)
                    """,
                    (bid, client_id, clean_name, city.strip(), timezone.strip() or "Asia/Kolkata", telephony_did.strip(), now.isoformat()),
                )
                conn.commit()
        rec = BranchRecord(
            id=bid,
            client_id=client_id,
            name=clean_name,
            city=city.strip(),
            timezone=timezone.strip() or "Asia/Kolkata",
            telephony_did=telephony_did.strip(),
            created_at=now,
        )
        if not self.is_sqlite_enabled:
            self._branches.append(rec)
        return rec

    def list_branches(self, client_id: str) -> list[BranchRecord]:
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    "SELECT * FROM branches WHERE client_id = %s ORDER BY created_at ASC",
                    (client_id,),
                )
                return [
                    BranchRecord(
                        id=str(r["id"]),
                        client_id=r["client_id"],
                        name=r["name"],
                        city=r["city"] or "",
                        timezone=r["timezone"],
                        telephony_did=r["telephony_did"] or "",
                        is_active=bool(r["is_active"]),
                        created_at=_parse_dt(r["created_at"]),
                    )
                    for r in cur.fetchall()
                ]
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                rows = conn.execute(
                    "SELECT * FROM branches WHERE client_id = ? ORDER BY created_at ASC",
                    (client_id,),
                ).fetchall()
                return [
                    BranchRecord(
                        id=r["id"],
                        client_id=r["client_id"],
                        name=r["name"],
                        city=r["city"] or "",
                        timezone=r["timezone"],
                        telephony_did=r["telephony_did"] or "",
                        is_active=bool(r["is_active"]),
                        created_at=_parse_dt(r["created_at"]),
                    )
                    for r in rows
                ]
        return [b for b in self._branches if b.client_id == client_id]

    def create_department(
        self,
        *,
        client_id: str,
        name: str,
        branch_id: str | None = None,
        escalation_phone: str = "",
    ) -> DepartmentRecord:
        did = str(uuid4())
        now = datetime.now(UTC)
        clean_name = name.strip()
        clean_branch = branch_id.strip() if branch_id else None
        if clean_branch == "":
            clean_branch = None
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    INSERT INTO departments (id, client_id, branch_id, name, escalation_phone, created_at)
                    VALUES (%s::uuid, %s, %s::uuid, %s, %s, %s)
                    RETURNING *
                    """,
                    (did, client_id, clean_branch, clean_name, escalation_phone.strip(), now),
                )
                r = cur.fetchone()
                conn.commit()
                return DepartmentRecord(
                    id=str(r["id"]),
                    client_id=r["client_id"],
                    branch_id=str(r["branch_id"]) if r["branch_id"] else None,
                    name=r["name"],
                    escalation_phone=r["escalation_phone"] or "",
                    created_at=_parse_dt(r["created_at"]),
                )
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO departments (id, client_id, branch_id, name, escalation_phone, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (did, client_id, clean_branch, clean_name, escalation_phone.strip(), now.isoformat()),
                )
                conn.commit()
        rec = DepartmentRecord(
            id=did,
            client_id=client_id,
            branch_id=clean_branch,
            name=clean_name,
            escalation_phone=escalation_phone.strip(),
            created_at=now,
        )
        if not self.is_sqlite_enabled:
            self._departments.append(rec)
        return rec

    def list_departments(self, client_id: str) -> list[DepartmentRecord]:
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    "SELECT * FROM departments WHERE client_id = %s ORDER BY created_at ASC",
                    (client_id,),
                )
                return [
                    DepartmentRecord(
                        id=str(r["id"]),
                        client_id=r["client_id"],
                        branch_id=str(r["branch_id"]) if r["branch_id"] else None,
                        name=r["name"],
                        escalation_phone=r["escalation_phone"] or "",
                        created_at=_parse_dt(r["created_at"]),
                    )
                    for r in cur.fetchall()
                ]
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                rows = conn.execute(
                    "SELECT * FROM departments WHERE client_id = ? ORDER BY created_at ASC",
                    (client_id,),
                ).fetchall()
                return [
                    DepartmentRecord(
                        id=r["id"],
                        client_id=r["client_id"],
                        branch_id=r["branch_id"],
                        name=r["name"],
                        escalation_phone=r["escalation_phone"] or "",
                        created_at=_parse_dt(r["created_at"]),
                    )
                    for r in rows
                ]
        return [d for d in self._departments if d.client_id == client_id]

    def log_security_event(
        self,
        *,
        event_type: str,
        client_id: str = "*",
        actor_user_id: str | None = None,
        ip_address: str = "",
        detail: dict[str, Any] | None = None,
    ) -> SecurityAuditRecord:
        eid = str(uuid4())
        now = datetime.now(UTC)
        payload = detail or {}
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id or "*") as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    INSERT INTO security_audit_logs (
                        id, client_id, actor_user_id, event_type, ip_address, detail, created_at
                    ) VALUES (%s::uuid, %s, %s::uuid, %s, %s, %s::jsonb, %s)
                    RETURNING *
                    """,
                    (eid, client_id or "*", actor_user_id, event_type, ip_address[:64], json.dumps(payload), now),
                )
                r = cur.fetchone()
                conn.commit()
                return SecurityAuditRecord(
                    id=str(r["id"]),
                    client_id=r["client_id"],
                    actor_user_id=str(r["actor_user_id"]) if r["actor_user_id"] else None,
                    event_type=r["event_type"],
                    ip_address=r["ip_address"] or "",
                    detail=dict(r["detail"] or {}),
                    created_at=_parse_dt(r["created_at"]),
                )
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO security_audit_logs (
                        id, client_id, actor_user_id, event_type, ip_address, detail_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (eid, client_id or "*", actor_user_id, event_type, ip_address[:64], json.dumps(payload), now.isoformat()),
                )
                conn.commit()
        rec = SecurityAuditRecord(
            id=eid,
            client_id=client_id or "*",
            actor_user_id=actor_user_id,
            event_type=event_type,
            ip_address=ip_address[:64],
            detail=payload,
            created_at=now,
        )
        if not self.is_sqlite_enabled:
            self._audit_logs.append(rec)
        return rec

    def list_security_events(
        self,
        *,
        client_id: str | None = None,
        limit: int = 100,
    ) -> list[SecurityAuditRecord]:
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id or "*") as conn,
                conn.cursor() as cur,
            ):
                if client_id:
                    cur.execute(
                        "SELECT * FROM security_audit_logs WHERE client_id = %s ORDER BY created_at DESC LIMIT %s",
                        (client_id, limit),
                    )
                else:
                    cur.execute(
                        "SELECT * FROM security_audit_logs ORDER BY created_at DESC LIMIT %s",
                        (limit,),
                    )
                return [
                    SecurityAuditRecord(
                        id=str(r["id"]),
                        client_id=r["client_id"],
                        actor_user_id=str(r["actor_user_id"]) if r["actor_user_id"] else None,
                        event_type=r["event_type"],
                        ip_address=r["ip_address"] or "",
                        detail=dict(r["detail"] or {}),
                        created_at=_parse_dt(r["created_at"]),
                    )
                    for r in cur.fetchall()
                ]
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                if client_id:
                    rows = conn.execute(
                        "SELECT * FROM security_audit_logs WHERE client_id = ? ORDER BY created_at DESC LIMIT ?",
                        (client_id, limit),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT * FROM security_audit_logs ORDER BY created_at DESC LIMIT ?",
                        (limit,),
                    ).fetchall()
                return [
                    SecurityAuditRecord(
                        id=r["id"],
                        client_id=r["client_id"],
                        actor_user_id=r["actor_user_id"],
                        event_type=r["event_type"],
                        ip_address=r["ip_address"] or "",
                        detail=json.loads(r["detail_json"] or "{}"),
                        created_at=_parse_dt(r["created_at"]),
                    )
                    for r in rows
                ]
        items = [a for a in self._audit_logs if not client_id or a.client_id == client_id]
        return list(reversed(items[-limit:]))
