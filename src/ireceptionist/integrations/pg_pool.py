"""Shared PostgreSQL connection pooling with statement timeouts and RLS tenant context."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from threading import Lock
from typing import Any
from urllib.parse import urlparse

import psycopg
from psycopg.rows import tuple_row
from psycopg_pool import ConnectionPool, PoolTimeout

from ireceptionist.settings import AppSettings, get_settings

_POOLS: dict[str, ConnectionPool] = {}
_POOLS_LOCK = Lock()


def _pool_kwargs_for_dsn(dsn: str) -> dict[str, Any]:
    """Configure psycopg connection kwargs safely for direct Postgres and Supabase poolers."""
    parsed = urlparse(dsn)
    host = (parsed.hostname or "").lower()
    is_supabase = host.endswith((".supabase.co", ".supabase.com"))
    kwargs: dict[str, Any] = {
        "connect_timeout": 10,
        # Disable auto-prepared statements so Supavisor/PgBouncer transaction pooling works cleanly
        "prepare_threshold": None,
    }
    if is_supabase and "sslmode=" not in dsn.lower():
        kwargs["sslmode"] = "require"
    return kwargs


def get_pg_pool(database_url: str) -> ConnectionPool:
    """Return a cached ConnectionPool for `database_url` with bounded size and timeouts."""
    dsn = database_url.strip()
    if not dsn:
        raise ValueError("database_url must be non-empty for PostgreSQL pool.")
    with _POOLS_LOCK:
        pool = _POOLS.get(dsn)
        if pool is None or pool.closed:
            pool = ConnectionPool(
                conninfo=dsn,
                min_size=1,
                max_size=10,
                timeout=10.0,
                check=ConnectionPool.check_connection,
                kwargs=_pool_kwargs_for_dsn(dsn),
                open=True,
            )
            _POOLS[dsn] = pool
        return pool


@contextmanager
def pg_connection(
    database_url: str,
    *,
    row_factory: Any = None,
    tenant_id: str | None = None,
    system: bool = False,
) -> Iterator[Any]:
    """Use tenant scope by default and the separate platform role for explicit system work."""
    tenant_scope = (tenant_id or "").strip()
    if tenant_scope == "*" or (system and tenant_scope):
        raise ValueError("A PostgreSQL transaction needs a tenant scope or explicit system access.")
    effective_dsn = database_url
    if system:
        settings = get_settings()
        system_dsn = settings.system_database_url.strip()
        if settings.app_env.lower() == "production" and not system_dsn:
            raise RuntimeError("SYSTEM_DATABASE_URL is required for platform PostgreSQL operations.")
        if system_dsn:
            if database_url.strip() != settings.database_url.strip():
                raise RuntimeError("System PostgreSQL pool does not match the configured runtime database.")
            effective_dsn = system_dsn

    pool = get_pg_pool(effective_dsn)
    with pool.connection() as conn:
        conn.row_factory = row_factory or tuple_row
        try:
            with conn.cursor() as cur:
                cur.execute("SET LOCAL statement_timeout = 10000")
                cur.execute(
                    "SELECT set_config('app.current_client_id', %s, true)",
                    ("*" if system else tenant_scope,),
                )
            yield conn
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.row_factory = tuple_row


def validate_pg_runtime_roles(settings: AppSettings) -> None:
    """Refuse production startup if either database role can bypass its intended policies."""
    runtime_dsn = settings.database_url.strip()
    system_dsn = settings.system_database_url.strip()
    if not system_dsn.startswith(("postgresql://", "postgres://")) or system_dsn == runtime_dsn:
        raise RuntimeError("Production requires a separate PostgreSQL SYSTEM_DATABASE_URL.")

    database_names = []
    for dsn, system in ((runtime_dsn, False), (system_dsn, True)):
        try:
            with pg_connection(dsn) as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT current_database(),
                           NOT (rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication),
                           pg_has_role(current_user, 'irecep_app', 'USAGE'),
                           pg_has_role(current_user, 'irecep_system', 'MEMBER'),
                           pg_has_role(current_user, 'irecep_system', 'USAGE'),
                           EXISTS (
                               SELECT 1 FROM pg_policies
                               WHERE schemaname = 'public' AND tablename = 'call_transcripts'
                                 AND policyname = 'system_call_transcripts'
                           )
                    FROM pg_roles WHERE rolname = current_user
                    """
                )
                row = cur.fetchone()
        except (psycopg.Error, PoolTimeout, OSError, ValueError):
            raise RuntimeError("Could not verify production PostgreSQL roles and policies.") from None
        if not row:
            raise RuntimeError("Could not inspect the production PostgreSQL role.")
        name, restricted, app_role, system_member, system_inherited, policy_installed = row
        if not (restricted and app_role and system_member == system and system_inherited == system and policy_installed):
            raise RuntimeError("Production PostgreSQL roles or tenant policies are incorrectly configured.")
        database_names.append(name)
    if database_names[0] != database_names[1]:
        raise RuntimeError("Production PostgreSQL pools must connect to the same database.")


def check_pg_health(database_url: str) -> bool:
    """Return True when PostgreSQL responds cleanly to SELECT 1."""
    if not database_url.strip():
        return True
    try:
        with pg_connection(database_url) as conn, conn.cursor() as cur:
            cur.execute("SELECT 1")
            row = cur.fetchone()
            return bool(row and row[0] == 1)
    except (psycopg.Error, PoolTimeout, OSError, ValueError):
        return False


def close_all_pg_pools() -> None:
    """Close all open PostgreSQL connection pools cleanly on shutdown."""
    with _POOLS_LOCK:
        for pool in _POOLS.values():
            if not pool.closed:
                pool.close()
        _POOLS.clear()
