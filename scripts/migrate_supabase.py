"""Apply pending checksummed PostgreSQL migrations."""

from __future__ import annotations

import argparse
import hashlib
import secrets
import sys
from pathlib import Path
from urllib.parse import quote, urlparse, urlunparse

import psycopg
from psycopg import sql

from ireceptionist.config.loader import sync_yaml_tenants_to_db
from ireceptionist.integrations.auth_storage import AuthStorage
from ireceptionist.settings import get_settings


def apply_migrations(conn, files: list[Path], baseline: int = 0) -> list[str]:
    """Run in autocommit mode with one transaction per file and a serialized ledger."""
    if not conn.autocommit:
        raise ValueError("Migration connection requires autocommit")
    sources = [(path.name, path.read_bytes()) for path in files]
    checks = [(name, hashlib.sha256(raw).hexdigest()) for name, raw in sources]
    if [int(name.split("_")[0]) for name, _ in sources] != list(
        range(1, len(files) + 1)
    ):
        raise ValueError("Migration numbers must be contiguous starting at 001")
    if not 0 <= baseline <= len(files):
        raise ValueError("Invalid baseline")
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(19123001)")
        conn.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
            filename text PRIMARY KEY, checksum text NOT NULL, applied_at timestamptz DEFAULT now()
        )""")
        previous = conn.execute(
            "SELECT filename,checksum FROM schema_migrations ORDER BY filename"
        ).fetchall()
        if previous != checks[: len(previous)]:
            raise ValueError("Migration checksum or order changed")
        if baseline:
            if (
                previous
                or not conn.execute("SELECT to_regclass('call_sessions')").fetchone()[0]
            ):
                raise ValueError(
                    "Baseline requires a reviewed, existing, untracked database"
                )
            for row in checks[:baseline]:
                conn.execute(
                    "INSERT INTO schema_migrations(filename,checksum) VALUES(%s,%s)",
                    row,
                )
        elif (
            not previous
            and conn.execute("SELECT to_regclass('call_sessions')").fetchone()[0]
        ):
            raise ValueError(
                "Existing schema without ledger. Verify migrations and pass --baseline-through once."
            )
    applied = []
    for (name, raw), (_, digest) in zip(sources, checks, strict=True):
        with conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(19123001)")
            seen = conn.execute(
                "SELECT checksum FROM schema_migrations WHERE filename=%s", (name,)
            ).fetchone()
            if seen:
                if seen[0] != digest:
                    raise ValueError(f"Migration checksum changed for {name}")
                continue
            conn.execute(raw.decode())
            conn.execute(
                "INSERT INTO schema_migrations(filename,checksum) VALUES(%s,%s)",
                (name, digest),
            )
            applied.append(name)
    return applied


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Migrate iReceptionist schema to Supabase PostgreSQL"
    )
    parser.add_argument(
        "--allow-local",
        action="store_true",
        help="Allow migrating a non-Supabase host in DATABASE_URL",
    )
    parser.add_argument(
        "--provision-runtime-role",
        action="store_true",
        help="Create or rotate least-privilege 'irecep_runtime' role inheriting 'irecep_app' (FORCE RLS compliant)",
    )
    parser.add_argument(
        "--baseline-through",
        type=int,
        default=0,
        help="Record reviewed legacy migrations up to this number as already applied",
    )
    parser.add_argument(
        "--schema-only",
        action="store_true",
        help="Skip provisioning and tenant bootstrap",
    )
    args = parser.parse_args()

    settings = get_settings()
    dsn = settings.database_url.strip()
    if not dsn.startswith(("postgresql://", "postgres://")):
        print(
            "ERROR: DATABASE_URL must be a valid PostgreSQL/Supabase connection string.",
            file=sys.stderr,
        )
        return 1

    host = (urlparse(dsn).hostname or "").lower()
    is_supabase = host.endswith((".supabase.co", ".supabase.com"))
    if not is_supabase and not args.allow_local:
        print(
            f"ERROR: DATABASE_URL host '{host}' is not Supabase (*.supabase.co / *.supabase.com). "
            "Update DATABASE_URL in .env to your Supabase Postgres URI and retry.",
            file=sys.stderr,
        )
        return 1

    mig_files = sorted(Path("migrations").glob("0*.sql"))
    if not mig_files:
        print("ERROR: No migration files found in migrations/.", file=sys.stderr)
        return 1

    conn_kwargs: dict[str, str] = {"connect_timeout": "15"}
    if is_supabase and "sslmode=" not in dsn.lower():
        conn_kwargs["sslmode"] = "require"

    with psycopg.connect(dsn, autocommit=True, **conn_kwargs) as conn:
        for name in apply_migrations(conn, mig_files, args.baseline_through):
            print(f"Applied {name}")
    if args.schema_only:
        return 0

    if args.provision_runtime_role:
        runtime_password = secrets.token_urlsafe(24)
        with psycopg.connect(dsn, **conn_kwargs) as conn, conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_roles WHERE rolname = 'irecep_runtime'")
            if cur.fetchone():
                cur.execute(
                    sql.SQL(
                        "ALTER ROLE irecep_runtime WITH LOGIN NOCREATEDB NOCREATEROLE INHERIT PASSWORD {}"
                    ).format(sql.Literal(runtime_password))
                )
            else:
                cur.execute(
                    sql.SQL(
                        "CREATE ROLE irecep_runtime WITH LOGIN NOCREATEDB NOCREATEROLE INHERIT PASSWORD {}"
                    ).format(sql.Literal(runtime_password))
                )
            cur.execute(
                "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'irecep_runtime'"
            )
            role_flags = cur.fetchone()
            if not role_flags or role_flags[0] or role_flags[1]:
                raise RuntimeError(
                    "irecep_runtime must not have SUPERUSER or BYPASSRLS privileges."
                )
            cur.execute("GRANT irecep_app TO irecep_runtime")
            cur.execute("GRANT USAGE ON SCHEMA public TO irecep_runtime")
            cur.execute(
                "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO irecep_runtime"
            )
            cur.execute(
                "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO irecep_runtime"
            )
            cur.execute(
                "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO irecep_runtime"
            )
            cur.execute(
                "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO irecep_runtime"
            )
            conn.commit()
        parsed = urlparse(dsn)
        netloc_host = parsed.hostname or "localhost"
        if parsed.port:
            netloc_host = f"{netloc_host}:{parsed.port}"
        runtime_dsn = urlunparse(
            (
                parsed.scheme,
                f"irecep_runtime:{quote(runtime_password, safe='')}@{netloc_host}",
                parsed.path,
                parsed.params,
                parsed.query,
                "",
            )
        )
        print(f"Least-privilege RLS runtime DATABASE_URL={runtime_dsn}")

    synced = sync_yaml_tenants_to_db(
        settings.client_configs_dir, dsn, only_if_empty=True
    )
    if settings.bootstrap_superadmin_email and settings.bootstrap_superadmin_password:
        AuthStorage(database_url=dsn).ensure_bootstrap_superadmin(
            settings.bootstrap_superadmin_email,
            settings.bootstrap_superadmin_password,
        )

    with psycopg.connect(dsn, **conn_kwargs) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
        )
        tables = [r[0] for r in cur.fetchall()]
        cur.execute("SELECT count(*) FROM tenants")
        tenants_count = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM users")
        users_count = cur.fetchone()[0]

    print(
        f"Supabase ready: host={host} tables={len(tables)} tenants={tenants_count} users={users_count} newly_synced={synced}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
