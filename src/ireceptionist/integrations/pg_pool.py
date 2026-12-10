"""Shared PostgreSQL connection pooling with statement timeouts, pipelining, and RLS tenant context."""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from threading import Lock
from types import TracebackType
from typing import Any, Self
from urllib.parse import urlparse

import psycopg
from psycopg.pq import TransactionStatus
from psycopg.rows import tuple_row
from psycopg_pool import ConnectionPool, PoolTimeout

_POOLS: dict[str, ConnectionPool] = {}
_POOLS_LOCK = Lock()
_CONN_LAST_USED: dict[int, float] = {}
_CHECK_IDLE_AFTER_SECONDS = 45.0


def _pool_kwargs_for_dsn(dsn: str) -> dict[str, Any]:
    """Configure psycopg connection kwargs safely for direct Postgres and Supabase poolers."""
    parsed = urlparse(dsn)
    host = (parsed.hostname or "").lower()
    is_supabase = host.endswith((".supabase.co", ".supabase.com"))
    kwargs: dict[str, Any] = {
        "connect_timeout": 10,
        # Disable auto-prepared statements so Supavisor/PgBouncer transaction pooling works cleanly
        "prepare_threshold": None,
        "keepalives": 1,
        "keepalives_idle": 30,
        "keepalives_interval": 10,
        "keepalives_count": 3,
    }
    if is_supabase and "sslmode=" not in dsn.lower():
        kwargs["sslmode"] = "require"
    return kwargs


def _configure_connection(conn: psycopg.Connection[Any]) -> None:
    """Apply default session statement timeout once per physical connection."""
    conn.execute("SET statement_timeout = 10000")
    conn.commit()
    _CONN_LAST_USED[id(conn)] = time.monotonic()


def _check_if_stale(conn: psycopg.Connection[Any]) -> None:
    """Skip health-check round-trips on recently active pooled connections."""
    last_used = _CONN_LAST_USED.get(id(conn))
    if last_used is not None and (time.monotonic() - last_used) < _CHECK_IDLE_AFTER_SECONDS:
        return
    ConnectionPool.check_connection(conn)
    _CONN_LAST_USED[id(conn)] = time.monotonic()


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
                max_size=20,
                max_idle=300.0,
                max_lifetime=1800.0,
                timeout=10.0,
                check=_check_if_stale,
                configure=_configure_connection,
                kwargs=_pool_kwargs_for_dsn(dsn),
                open=True,
            )
            _POOLS[dsn] = pool
        return pool


class _PipelinedCursorProxy:
    """Flushes the initial `BEGIN + set_config` pipeline on the first `execute`."""

    def __init__(self, cursor: Any, conn_proxy: _PipelinedConnectionProxy) -> None:
        self._cursor = cursor
        self._conn_proxy = conn_proxy

    def execute(self, *args: Any, **kwargs: Any) -> Any:
        try:
            self._cursor.execute(*args, **kwargs)
        finally:
            self._conn_proxy.flush_initial_pipeline()
        return self

    def executemany(self, *args: Any, **kwargs: Any) -> Any:
        try:
            self._cursor.executemany(*args, **kwargs)
        finally:
            self._conn_proxy.flush_initial_pipeline()
        return self

    def __enter__(self) -> Self:
        self._cursor.__enter__()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> Any:
        return self._cursor.__exit__(exc_type, exc, tb)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._cursor, name)


class _PipelinedConnectionProxy:
    """Batches `BEGIN + set_config` with the caller's first query, then runs normal sync SQL."""

    def __init__(
        self,
        conn: psycopg.Connection[Any],
        pipe: Any,
        *,
        effective_tenant: str,
        read_only: bool,
    ) -> None:
        self._conn = conn
        self._pipe: Any = pipe
        self._effective_tenant = effective_tenant
        self._read_only = read_only

    def flush_initial_pipeline(self) -> None:
        """Exit the initial pipeline so `BEGIN + set_config + first query` ship in 1 RTT."""
        if self._pipe is not None:
            pipe = self._pipe
            self._pipe = None
            pipe.__exit__(None, None, None)

    def commit(self) -> None:
        self.flush_initial_pipeline()
        if self._conn.info.transaction_status != TransactionStatus.IDLE:
            self._conn.execute("COMMIT")

    def rollback(self) -> None:
        self.flush_initial_pipeline()
        if self._conn.info.transaction_status != TransactionStatus.IDLE:
            self._conn.execute("ROLLBACK")

    def cursor(self, *args: Any, **kwargs: Any) -> Any:
        cur = self._conn.cursor(*args, **kwargs)
        if self._pipe is not None:
            return _PipelinedCursorProxy(cur, self)
        return cur

    def execute(self, *args: Any, **kwargs: Any) -> Any:
        try:
            return self._conn.execute(*args, **kwargs)
        finally:
            self.flush_initial_pipeline()

    @property
    def row_factory(self) -> Any:
        return self._conn.row_factory

    @row_factory.setter
    def row_factory(self, value: Any) -> None:
        self._conn.row_factory = value

    def __getattr__(self, name: str) -> Any:
        return getattr(self._conn, name)


@contextmanager
def pg_connection(
    database_url: str,
    *,
    row_factory: Any = None,
    tenant_id: str | None = None,
    read_only: bool = False,
) -> Iterator[Any]:
    """Borrow a pooled PostgreSQL connection and set transaction-local RLS tenant context."""
    pool = get_pg_pool(database_url)
    effective_tenant = tenant_id.strip() if tenant_id and tenant_id.strip() else "*"
    with pool.connection() as conn:
        if read_only and effective_tenant == "*":
            prev_autocommit = conn.autocommit
            conn.autocommit = True
            conn.row_factory = row_factory or tuple_row
            try:
                yield conn
            finally:
                conn.row_factory = tuple_row
                if not conn.closed and conn.autocommit != prev_autocommit:
                    conn.autocommit = prev_autocommit
                _CONN_LAST_USED[id(conn)] = time.monotonic()
            return

        prev_autocommit = conn.autocommit
        conn.autocommit = True
        conn.row_factory = row_factory or tuple_row
        pipe = conn.pipeline()
        pipe.__enter__()
        proxy = _PipelinedConnectionProxy(
            conn,
            pipe,
            effective_tenant=effective_tenant,
            read_only=read_only,
        )
        try:
            conn.execute("BEGIN READ ONLY" if read_only else "BEGIN")
            conn.execute(
                "SELECT set_config('statement_timeout', '10000', true), "
                "set_config('app.current_client_id', %s, true)",
                (effective_tenant,),
            )
            yield proxy
            proxy.flush_initial_pipeline()
            if not conn.closed and conn.info.transaction_status != TransactionStatus.IDLE:
                conn.execute("COMMIT" if read_only else "ROLLBACK")
        except Exception:
            if proxy._pipe is not None:
                p = proxy._pipe
                proxy._pipe = None
                try:
                    p.__exit__(None, None, None)
                except psycopg.Error:
                    pass
            try:
                if not conn.closed and conn.info.transaction_status != TransactionStatus.IDLE:
                    conn.execute("ROLLBACK")
            except psycopg.Error:
                pass
            raise
        finally:
            if proxy._pipe is not None:
                p = proxy._pipe
                proxy._pipe = None
                try:
                    p.__exit__(None, None, None)
                except psycopg.Error:
                    pass
            try:
                if not conn.closed and conn.info.transaction_status != TransactionStatus.IDLE:
                    conn.execute("ROLLBACK")
            except psycopg.Error:
                pass
            conn.row_factory = tuple_row
            if not conn.closed and conn.autocommit != prev_autocommit:
                conn.autocommit = prev_autocommit
            _CONN_LAST_USED[id(conn)] = time.monotonic()


@contextmanager
def pg_pipeline(
    database_url: str,
    *,
    row_factory: Any = None,
    tenant_id: str | None = None,
) -> Iterator[psycopg.Connection[Any]]:
    """Batch multiple queries with RLS context into one network round-trip."""
    pool = get_pg_pool(database_url)
    effective_tenant = tenant_id.strip() if tenant_id and tenant_id.strip() else "*"
    with pool.connection() as conn:
        prev_autocommit = conn.autocommit
        conn.autocommit = True
        conn.row_factory = row_factory or tuple_row
        try:
            with conn.pipeline():
                conn.execute("BEGIN")
                conn.execute(
                    "SELECT set_config('statement_timeout', '10000', true), "
                    "set_config('app.current_client_id', %s, true)",
                    (effective_tenant,),
                )
                yield conn
                conn.execute("COMMIT")
        except Exception:
            try:
                if not conn.closed:
                    conn.execute("ROLLBACK")
            except psycopg.Error:
                pass
            raise
        finally:
            conn.row_factory = tuple_row
            if not conn.closed and conn.autocommit != prev_autocommit:
                conn.autocommit = prev_autocommit
            _CONN_LAST_USED[id(conn)] = time.monotonic()


def check_pg_health(database_url: str) -> bool:
    """Return True when PostgreSQL responds cleanly to SELECT 1."""
    if not database_url.strip():
        return True
    try:
        with pg_connection(database_url, read_only=True) as conn, conn.cursor() as cur:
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
        _CONN_LAST_USED.clear()
