"""Authentication, multi-tenant memberships, sessions, and team invites storage."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row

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
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS password_reset_tokens (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT,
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
    except Exception:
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
        return conn

    @staticmethod
    def _row_to_user(r: Any, *, is_sqlite: bool = False) -> UserRecord:
        return UserRecord(
            id=r["id"] if is_sqlite else str(r["id"]),
            email=r["email"],
            password_hash=r["password_hash"] or "",
            full_name=r["full_name"],
            phone=r["phone"] or "",
            google_sub=r["google_sub"],
            global_role=r["global_role"],
            is_active=bool(r["is_active"]) if is_sqlite else r["is_active"],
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
    ) -> UserRecord:
        norm_email = email.strip().lower()
        pw_hash = hash_password(password) if password else ""
        now = datetime.now(UTC)

        if self.is_postgres_enabled:
            with (
                psycopg.connect(self._database_url, row_factory=dict_row) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    INSERT INTO users (email, password_hash, full_name, phone, google_sub, global_role)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING *
                    """,
                    (norm_email, pw_hash, full_name.strip(), phone.strip(), google_sub, global_role),
                )
                row = cur.fetchone()
                conn.commit()
                return self._row_to_user(row)

        if self.is_sqlite_enabled:
            uid = str(uuid4())
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO users (id, email, password_hash, full_name, phone, google_sub, global_role, is_active, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
                    """,
                    (uid, norm_email, pw_hash, full_name.strip(), phone.strip(), google_sub, global_role, now.isoformat()),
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
            created_at=now,
        )
        self._users[uid] = rec
        return rec

    def get_user_by_email(self, email: str) -> UserRecord | None:
        norm_email = email.strip().lower()
        if self.is_postgres_enabled:
            with (
                psycopg.connect(self._database_url, row_factory=dict_row) as conn,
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
                psycopg.connect(self._database_url, row_factory=dict_row) as conn,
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

    def link_google_sub(self, user_id: str, google_sub: str) -> None:
        if not google_sub:
            return
        if self.is_postgres_enabled:
            with psycopg.connect(self._database_url) as conn, conn.cursor() as cur:
                cur.execute("UPDATE users SET google_sub = %s WHERE id = %s::uuid", (google_sub, user_id))
                conn.commit()
            return
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute("UPDATE users SET google_sub = ? WHERE id = ?", (google_sub, user_id))
                conn.commit()
            return
        if user_id in self._users:
            self._users[user_id].google_sub = google_sub

    def update_user_profile(
        self, user_id: str, *, full_name: str | None = None, phone: str | None = None
    ) -> UserRecord | None:
        user = self.get_user_by_id(user_id)
        if user is None:
            return None
        new_name = full_name.strip() if full_name is not None else user.full_name
        new_phone = phone.strip() if phone is not None else user.phone
        if self.is_postgres_enabled:
            with (
                psycopg.connect(self._database_url, row_factory=dict_row) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    "UPDATE users SET full_name = %s, phone = %s WHERE id = %s::uuid RETURNING *",
                    (new_name, new_phone, user_id),
                )
                r = cur.fetchone()
                conn.commit()
                return self._row_to_user(r) if r else None
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    "UPDATE users SET full_name = ?, phone = ? WHERE id = ?",
                    (new_name, new_phone, user_id),
                )
                conn.commit()
            return self.get_user_by_id(user_id)
        user.full_name = new_name
        user.phone = new_phone
        return user

    def update_password(self, user_id: str, new_password: str) -> bool:
        pw_hash = hash_password(new_password)
        if self.is_postgres_enabled:
            with psycopg.connect(self._database_url) as conn, conn.cursor() as cur:
                cur.execute("UPDATE users SET password_hash = %s WHERE id = %s::uuid", (pw_hash, user_id))
                conn.commit()
                return cur.rowcount > 0
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                cur = conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (pw_hash, user_id))
                conn.commit()
                return cur.rowcount > 0
        if user_id in self._users:
            self._users[user_id].password_hash = pw_hash
            return True
        return False

    def upsert_membership(
        self, *, user_id: str, client_id: str, role: ClientRole
    ) -> MembershipRecord:
        now = datetime.now(UTC)
        if self.is_postgres_enabled:
            with (
                psycopg.connect(self._database_url, row_factory=dict_row) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    INSERT INTO client_memberships (user_id, client_id, role)
                    VALUES (%s::uuid, %s, %s)
                    ON CONFLICT (user_id, client_id) DO UPDATE SET role = EXCLUDED.role
                    RETURNING *
                    """,
                    (user_id, client_id, role),
                )
                r = cur.fetchone()
                conn.commit()
                return self._row_to_membership(r)
        if self.is_sqlite_enabled:
            mid = str(uuid4())
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO client_memberships (id, user_id, client_id, role, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(user_id, client_id) DO UPDATE SET role = excluded.role
                    """,
                    (mid, user_id, client_id, role, now.isoformat()),
                )
                conn.commit()
                r = conn.execute(
                    "SELECT * FROM client_memberships WHERE user_id = ? AND client_id = ?",
                    (user_id, client_id),
                ).fetchone()
                return self._row_to_membership(r, is_sqlite=True)
        for m in self._memberships:
            if m.user_id == user_id and m.client_id == client_id:
                m.role = role
                return m
        rec = MembershipRecord(id=str(uuid4()), user_id=user_id, client_id=client_id, role=role, created_at=now)
        self._memberships.append(rec)
        return rec

    def list_memberships_for_user(self, user_id: str) -> list[MembershipRecord]:
        if self.is_postgres_enabled:
            with (
                psycopg.connect(self._database_url, row_factory=dict_row) as conn,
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
                psycopg.connect(self._database_url, row_factory=dict_row) as conn,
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
                psycopg.connect(self._database_url, row_factory=dict_row) as conn,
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
        session: SessionRecord | None = None

        if self.is_postgres_enabled:
            with (
                psycopg.connect(self._database_url, row_factory=dict_row) as conn,
                conn.cursor() as cur,
            ):
                cur.execute("SELECT * FROM user_sessions WHERE id = %s", (token_hash,))
                r = cur.fetchone()
                session = self._row_to_session(r) if r else None
        elif self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                r = conn.execute("SELECT * FROM user_sessions WHERE id = ?", (token_hash,)).fetchone()
                session = self._row_to_session(r, is_sqlite=True) if r else None
        else:
            session = self._sessions.get(token_hash)

        if session is None or session.revoked_at is not None:
            return None
        if session.expires_at <= datetime.now(UTC):
            return None

        user = self.get_user_by_id(session.user_id)
        if user is None or not user.is_active:
            return None
        memberships = self.list_memberships_for_user(user.id)
        return user, session, memberships

    def revoke_session(self, raw_token: str) -> None:
        if not raw_token:
            return
        token_hash = _hash_session_token(raw_token)
        now = datetime.now(UTC)
        if self.is_postgres_enabled:
            with psycopg.connect(self._database_url) as conn, conn.cursor() as cur:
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
        now = datetime.now(UTC)
        if self.is_postgres_enabled:
            with psycopg.connect(self._database_url) as conn, conn.cursor() as cur:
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
                psycopg.connect(self._database_url, row_factory=dict_row) as conn,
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
                psycopg.connect(self._database_url, row_factory=dict_row) as conn,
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

    def mark_invite_accepted(self, token: str) -> None:
        now = datetime.now(UTC)
        if self.is_postgres_enabled:
            with psycopg.connect(self._database_url) as conn, conn.cursor() as cur:
                cur.execute("UPDATE team_invites SET accepted_at = %s WHERE token = %s", (now, token))
                conn.commit()
            return
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute("UPDATE team_invites SET accepted_at = ? WHERE token = ?", (now.isoformat(), token))
                conn.commit()
            return
        if token in self._invites:
            self._invites[token].accepted_at = now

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
            with psycopg.connect(self._database_url) as conn, conn.cursor() as cur:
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
                psycopg.connect(self._database_url, row_factory=dict_row) as conn,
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
        self.revoke_all_user_sessions(user_id)
        return True
