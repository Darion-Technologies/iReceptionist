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
) -> Iterator[Any]:
    """Borrow a pooled PostgreSQL connection and set transaction-local RLS tenant context."""
    pool = get_pg_pool(database_url)
    with pool.connection() as conn:
        conn.row_factory = row_factory or tuple_row
        effective_tenant = tenant_id.strip() if tenant_id and tenant_id.strip() else "*"
        with conn.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = 10000")
            cur.execute("SELECT set_config('app.current_client_id', %s, true)", (effective_tenant,))
        try:
            yield conn
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.row_factory = tuple_row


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
