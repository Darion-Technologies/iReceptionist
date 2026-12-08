"""Apply immutable schema migrations atomically using a PostgreSQL migration role."""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

import psycopg

MIGRATION_LOCK_ID = 438860911
MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations"


def apply_migrations(dsn: str, files: list[Path], *, require_tls: bool) -> list[str]:
    """Lock and apply all pending migrations, recording each checksum in the same transaction."""
    applied: list[str] = []
    options = {"sslmode": "require"} if require_tls and "sslmode=" not in dsn.lower() else {}
    with psycopg.connect(dsn, connect_timeout=15, **options) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (MIGRATION_LOCK_ID,))
        conn.execute("CREATE SCHEMA IF NOT EXISTS irecep_migrations")
        conn.execute("REVOKE ALL ON SCHEMA irecep_migrations FROM PUBLIC")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS irecep_migrations.applied (
                filename text PRIMARY KEY,
                sha256 text NOT NULL,
                applied_at timestamptz NOT NULL DEFAULT now()
            )
            """
        )
        previous = dict(conn.execute("SELECT filename, sha256 FROM irecep_migrations.applied"))
        for migration in files:
            content = migration.read_bytes()
            digest = hashlib.sha256(content).hexdigest()
            if migration.name in previous:
                if previous[migration.name] != digest:
                    raise RuntimeError(f"Previously applied migration changed: {migration.name}")
                continue
            conn.execute(content.decode("utf-8"), prepare=False)
            conn.execute(
                "INSERT INTO irecep_migrations.applied (filename, sha256) VALUES (%s, %s)",
                (migration.name, digest),
            )
            applied.append(migration.name)
    return applied


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-local", action="store_true", help="Allow an explicitly named non-Supabase host")
    args = parser.parse_args()

    dsn = os.environ.get("MIGRATION_DATABASE_URL", "").strip()
    if not dsn.startswith(("postgresql://", "postgres://")):
        print("MIGRATION_DATABASE_URL must name the PostgreSQL migration role.", file=sys.stderr)
        return 1

    host = (urlparse(dsn).hostname or "").lower()
    is_supabase = host.endswith((".supabase.co", ".supabase.com"))
    if not host or (not is_supabase and not args.allow_local):
        print("A Supabase hostname or explicit --allow-local is required.", file=sys.stderr)
        return 1

    files = sorted(MIGRATIONS_DIR.glob("0*.sql"))
    if not files:
        print("No numbered migration files found.", file=sys.stderr)
        return 1

    try:
        applied = apply_migrations(dsn, files, require_tls=is_supabase)
    except (psycopg.Error, OSError, RuntimeError) as error:
        print(f"Migration rolled back ({type(error).__name__}).", file=sys.stderr)
        if isinstance(error, RuntimeError):
            print(str(error), file=sys.stderr)
        return 1

    for migration in applied:
        print(f"Applied {migration}")
    print(f"Committed {len(applied)} migrations.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
