"""Non-destructive PostgreSQL backup and pg_restore integrity verification tool."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from time import monotonic
from urllib.parse import parse_qs, unquote, urlsplit

from ireceptionist.observability import redact_sensitive_text
from ireceptionist.settings import get_settings

REQUIRED_TABLES = (
    "tenants",
    "call_sessions",
    "call_transcripts",
    "qualified_leads",
    "site_visit_bookings",
    "users",
    "client_memberships",
    "user_sessions",
    "tenant_subscriptions",
    "usage_ledger",
    "invoices",
    "support_tickets",
    "rate_limit_buckets",
)


def _pg_env_and_args(dsn: str) -> tuple[dict[str, str], list[str]]:
    parsed = urlsplit(dsn)
    env = os.environ.copy()
    if parsed.password is not None:
        env["PGPASSWORD"] = unquote(parsed.password)
    query = parse_qs(parsed.query)
    if query.get("sslmode"):
        env["PGSSLMODE"] = query["sslmode"][0]

    args: list[str] = []
    if parsed.hostname:
        args.extend(["--host", parsed.hostname])
    if parsed.port:
        args.extend(["--port", str(parsed.port)])
    if parsed.username:
        args.extend(["--username", unquote(parsed.username)])
    dbname = unquote(parsed.path.lstrip("/"))
    if dbname:
        # pg tools accept conninfo in --dbname, so disallow ambiguous names.
        if "=" in dbname or "://" in dbname:
            raise ValueError("Database name must be a plain name.")
        args.extend(["--dbname", dbname])
    return env, args


def verify_backup_and_restore(
    database_url: str,
    *,
    restore_dsn: str = "",
) -> dict[str, object]:
    """Create and inspect a custom archive, optionally restoring into a fresh scratch database."""
    if not database_url:
        raise ValueError("DATABASE_URL is required to verify backups.")

    env, conn_args = _pg_env_and_args(database_url)
    with tempfile.TemporaryDirectory(prefix="irecep_backup_") as tmpdir:
        dump_path = Path(tmpdir) / "ireceptionist.dump"
        dump_cmd = [
            "pg_dump",
            "--format=custom",
            "--no-owner",
            f"--file={dump_path}",
            *conn_args,
        ]
        res = subprocess.run(
            dump_cmd,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if res.returncode != 0:
            raise RuntimeError(
                f"pg_dump failed ({res.returncode}): {redact_sensitive_text(res.stderr)}"
            )

        size_bytes = dump_path.stat().st_size
        if size_bytes <= 0:
            raise RuntimeError("pg_dump produced an empty archive.")

        list_res = subprocess.run(
            ["pg_restore", "--list", str(dump_path)],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if list_res.returncode != 0:
            raise RuntimeError(
                f"pg_restore --list failed ({list_res.returncode}): "
                f"{redact_sensitive_text(list_res.stderr)}"
            )

        toc_lines = [line for line in list_res.stdout.splitlines() if " TABLE " in line]
        missing_tables = [
            tbl
            for tbl in REQUIRED_TABLES
            if not any(f" {tbl} " in line or line.endswith(f" {tbl}") for line in toc_lines)
        ]
        if missing_tables:
            raise RuntimeError(f"Backup archive is missing required tables: {missing_tables}")

        restore_seconds = None
        if restore_dsn:
            if urlsplit(database_url).path == urlsplit(restore_dsn).path:
                raise ValueError("The scratch database must have a distinct name.")
            r_env, r_args = _pg_env_and_args(restore_dsn)
            r_cmd = [
                "pg_restore",
                "--single-transaction",
                "--exit-on-error",
                "--no-owner",
                *r_args,
                str(dump_path),
            ]
            restore_started = monotonic()
            r_res = subprocess.run(
                r_cmd,
                env=r_env,
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
            if r_res.returncode != 0:
                raise RuntimeError(
                    f"Scratch pg_restore failed ({r_res.returncode}): "
                    f"{redact_sensitive_text(r_res.stderr)}"
                )
            restore_seconds = round(monotonic() - restore_started, 3)

        return {
            "status": "ok",
            "archive_bytes": size_bytes,
            "tables_in_toc": len(toc_lines),
            "verified_required_tables": len(REQUIRED_TABLES),
            "restored_to_scratch": restore_seconds is not None,
            "restore_seconds": restore_seconds,
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dsn", default="", help="Override DATABASE_URL")
    parser.add_argument(
        "--restore-dsn",
        default="",
        help="Optional isolated scratch PostgreSQL DSN for full pg_restore dry-run",
    )
    args = parser.parse_args(argv)
    dsn = args.dsn.strip() or get_settings().database_url
    try:
        report = verify_backup_and_restore(dsn, restore_dsn=args.restore_dsn.strip())
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        print(json.dumps({"status": "error", "error": redact_sensitive_text(str(exc))}))
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
