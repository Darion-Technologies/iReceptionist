"""Apply all schema migrations (`001`..`010`) cleanly to Supabase PostgreSQL."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from urllib.parse import urlparse

import psycopg

from ireceptionist.config.loader import sync_yaml_tenants_to_db
from ireceptionist.integrations.auth_storage import AuthStorage
from ireceptionist.settings import get_settings


def main() -> int:
    parser = argparse.ArgumentParser(description="Migrate iReceptionist schema to Supabase PostgreSQL")
    parser.add_argument(
        "--allow-local",
        action="store_true",
        help="Allow migrating a non-Supabase host in DATABASE_URL",
    )
    args = parser.parse_args()

    settings = get_settings()
    dsn = settings.database_url.strip()
    if not dsn.startswith(("postgresql://", "postgres://")):
        print("ERROR: DATABASE_URL must be a valid PostgreSQL/Supabase connection string.", file=sys.stderr)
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

    with psycopg.connect(dsn, **conn_kwargs) as conn:
        for mig in mig_files:
            sql = mig.read_text(encoding="utf-8")
            conn.execute(sql)
            conn.commit()
            print(f"Applied {mig.name}")

    synced = sync_yaml_tenants_to_db(settings.client_configs_dir, dsn, only_if_empty=True)
    if settings.bootstrap_superadmin_email and settings.bootstrap_superadmin_password:
        AuthStorage(database_url=dsn).ensure_bootstrap_superadmin(
            settings.bootstrap_superadmin_email,
            settings.bootstrap_superadmin_password,
        )

    with psycopg.connect(dsn, **conn_kwargs) as conn, conn.cursor() as cur:
        cur.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename")
        tables = [r[0] for r in cur.fetchall()]
        cur.execute("SELECT count(*) FROM tenants")
        tenants_count = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM users")
        users_count = cur.fetchone()[0]

    print(f"Supabase ready: host={host} tables={len(tables)} tenants={tenants_count} users={users_count} newly_synced={synced}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
