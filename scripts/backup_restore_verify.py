"""Non-destructive PostgreSQL backup and pg_restore integrity verification tool."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from cryptography.exceptions import InvalidTag

from ireceptionist.integrations.call_connections import local_audio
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
    "call_audio",
    "call_delivery",
    "call_connections",
    "crm_context",
    "audio_import",
)


def _pg_env_and_args(dsn: str) -> tuple[dict[str, str], list[str]]:
    parsed = urlsplit(dsn)
    env = os.environ.copy()
    if parsed.password:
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
    dbname = parsed.path.lstrip("/")
    if dbname:
        args.extend(["--dbname", dbname])
    return env, args


def verify_backup_and_restore(
    database_url: str,
    *,
    restore_dsn: str = "",
) -> dict[str, object]:
    """Run pg_dump (custom format) + pg_restore --list and optional scratch DB restore."""
    if not database_url:
        raise ValueError("DATABASE_URL is required to verify backups.")

    if restore_dsn:
        source, target = urlsplit(database_url), urlsplit(restore_dsn)
        if not target.hostname or not target.path.strip("/") or (
            (source.hostname, source.port or 5432, source.path)
            == (target.hostname, target.port or 5432, target.path)
        ):
            raise ValueError("Provide a separate empty scratch database")
    env, conn_args = _pg_env_and_args(database_url)
    with tempfile.TemporaryDirectory(prefix="irecep_backup_") as tmpdir:
        dump_path = Path(tmpdir) / "ireceptionist.dump"
        dump_cmd = [
            "pg_dump",
            "--format=custom",
            "--no-owner",
            "--no-acl",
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
            if not any(
                f" {tbl} " in line or line.endswith(f" {tbl}") for line in toc_lines
            )
        ]
        if missing_tables:
            raise RuntimeError(
                f"Backup archive is missing required tables: {missing_tables}"
            )

        restored_to_scratch = False
        if restore_dsn:
            r_env, r_args = _pg_env_and_args(restore_dsn)
            r_cmd = [
                "pg_restore",
                "--single-transaction",
                "--exit-on-error",
                "--no-owner",
                "--no-acl",
                *r_args,
                str(dump_path),
            ]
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
            restored_to_scratch = True

        return {
            "status": "ok",
            "archive_bytes": size_bytes,
            "tables_in_toc": len(toc_lines),
            "verified_required_tables": len(REQUIRED_TABLES),
            "restored_to_scratch": restored_to_scratch,
        }


def verify_recording(settings, tenant: str, call_id: str) -> None:
    """Authenticate a restored local archive without printing customer content."""
    try:
        audio = local_audio(settings, tenant, call_id)
    except InvalidTag as exc:
        raise ValueError("Recording key mismatch or damaged ciphertext") from exc
    if not audio.startswith(b"OggS") or b"OpusHead" not in audio[:256]:
        raise ValueError("Expected an Ogg Opus recording")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dsn", default="", help="Override DATABASE_URL")
    parser.add_argument(
        "--restore-dsn",
        default="",
        help="Optional isolated scratch PostgreSQL DSN for full pg_restore dry-run",
    )
    parser.add_argument("--verify-local-audio", nargs=2, metavar=("TENANT", "CALL_ID"))
    args = parser.parse_args(argv)
    dsn = args.dsn.strip() or get_settings().database_url
    try:
        report = verify_backup_and_restore(dsn, restore_dsn=args.restore_dsn.strip())
        if args.verify_local_audio:
            verify_recording(get_settings(), *args.verify_local_audio)
            report["recording_verified"] = True
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(json.dumps({"status": "error", "error": redact_sensitive_text(str(exc))}))
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
