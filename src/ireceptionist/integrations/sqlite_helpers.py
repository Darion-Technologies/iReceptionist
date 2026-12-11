"""Shared thread-safe SQLite connection and one-time schema initialization helpers."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

_SCHEMA_INIT_LOCK = threading.Lock()
_INITIALIZED_SCHEMAS: set[tuple[str, int]] = set()


def ensure_sqlite_schema(
    conn: sqlite3.Connection,
    db_path: Path,
    schema_ddl: str,
    initialized_paths: set[tuple[str, int]] | None = None,
) -> None:
    """Execute `schema_ddl` at most once per `(resolved_path, hash(schema_ddl))`."""
    if str(db_path) == ":memory:":
        conn.executescript(schema_ddl)
        return
    cache = _INITIALIZED_SCHEMAS if initialized_paths is None else initialized_paths
    key = (str(db_path.resolve()), hash(schema_ddl))
    with _SCHEMA_INIT_LOCK:
        if key in cache and db_path.exists() and db_path.stat().st_size > 0:
            return
        conn.executescript(schema_ddl)
        cache.add(key)


def open_sqlite(
    db_path: Path,
    schema_ddl: str,
    initialized_paths: set[tuple[str, int]] | None = None,
) -> sqlite3.Connection:
    """Open a WAL-ready SQLite connection with `Row` factory and cached DDL initialization."""
    db_file = Path(db_path)
    if str(db_file) != ":memory:":
        db_file.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_file), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    ensure_sqlite_schema(conn, db_file, schema_ddl, initialized_paths=initialized_paths)
    return conn
