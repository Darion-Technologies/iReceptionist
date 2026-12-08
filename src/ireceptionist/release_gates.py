"""Evaluate release gates against operator-supplied verification records."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ireceptionist.integrations.pg_pool import close_all_pg_pools
from ireceptionist.settings import AppSettings, get_settings

REQUIREMENTS = {
    "A": (
        "Engineering baseline",
        (
            "clean_checkout", "locked_dependencies", "tests", "lint", "frontend_typecheck",
            "frontend_build", "docker_build", "ci_backend", "ci_frontend", "ci_container",
        ),
    ),
    "B": (
        "Secure demonstration",
        ("authentication", "tenant_isolation", "original_branding", "secret_scan", "demo_data", "demo_flows"),
    ),
    "C": (
        "Controlled paying pilot",
        (
            "live_telephone_call", "calendar_booking", "messaging_scope", "payment_process",
            "consent", "financial_metering", "measured_provider_costs", "backup_restoration",
            "monitoring", "human_fallback", "customer_onboarding",
        ),
    ),
    "D": (
        "General availability",
        (
            "pilot_results", "repeatable_deployment", "operational_support", "capacity_benchmarks",
            "security_remediation", "incident_procedures", "customer_feedback", "commercial_viability",
        ),
    ),
}
COMMIT_RE = re.compile(r"[a-f0-9]{40}")
CI_RUN_RE = re.compile(r"https://github\.com/Darion-Technologies/iReceptionist/actions/runs/[1-9][0-9]*")
MAX_EVIDENCE_BYTES = 256 * 1024


def _load_evidence(path: Path | None) -> tuple[dict[str, Any], str]:
    if path is None:
        return {}, "Release evidence file is not configured"
    try:
        with path.open("rb") as handle:
            raw = handle.read(MAX_EVIDENCE_BYTES + 1)
        if len(raw) > MAX_EVIDENCE_BYTES:
            return {}, "Release evidence file exceeds the size limit"
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            return {}, "Release evidence must be a JSON object keyed by check ID"
        return parsed, ""
    except (OSError, ValueError, RecursionError):
        return {}, "Release evidence could not be read"


def _check_record(check: str, record: object, commit: str, now: datetime) -> tuple[dict[str, str], str]:
    if not isinstance(record, dict):
        return {"status": "UNVERIFIED"}, "evidence missing"
    fields = ("status", "commit", "timestamp", "environment", "reference")
    if any(not isinstance(record.get(key), str) or not record[key].strip() for key in fields):
        return {"status": "UNVERIFIED"}, "incomplete evidence"
    if record["commit"] != commit:
        return {"status": "UNVERIFIED"}, "evidence belongs to a different commit"
    try:
        timestamp = datetime.fromisoformat(record["timestamp"])
    except ValueError:
        return {"status": "UNVERIFIED"}, "invalid evidence timestamp"
    if timestamp.utcoffset() is None or timestamp > now:
        return {"status": "UNVERIFIED"}, "evidence requires a past, timezone-aware timestamp"
    if check.startswith("ci_") and not (
        record["environment"] == "github-actions" and CI_RUN_RE.fullmatch(record["reference"])
    ):
        return {"status": "UNVERIFIED"}, "GitHub Actions run evidence required"
    status = record["status"]
    if status not in {"PASS", "FAIL", "BLOCKED", "UNVERIFIED"}:
        return {"status": "UNVERIFIED"}, "invalid evidence status"
    return {key: record[key] for key in fields}, "" if status == "PASS" else status.lower()


def evaluate_release_gates(
    settings: AppSettings | None = None,
    *,
    close_pools: bool = False,
) -> dict[str, Any]:
    """Fail Gate A without complete evidence and block dependent gates."""
    s = settings or get_settings()
    commit = s.release_commit.strip().lower()
    records, file_error = _load_evidence(s.release_evidence_file)
    commit_ok = bool(COMMIT_RE.fullmatch(commit))
    now = datetime.now(UTC)
    gates: dict[str, Any] = {}
    for gate, (name, required) in REQUIREMENTS.items():
        reasons = [file_error] if file_error else []
        if not commit_ok:
            reasons.append("A full release commit SHA is required")
        evidence = {}
        for check in required:
            report, reason = _check_record(check, records.get(check), commit, now)
            evidence[check] = report
            if reason:
                reasons.append(f"{check}: {reason}")
        checks = {check: report["status"] == "PASS" for check, report in evidence.items()}
        if gate == "A":
            # Local inventory is retained for diagnostics and has no bearing on readiness.
            root = Path.cwd()
            checks["migrations_count"] = len(list((root / "migrations").glob("0*.sql")))
        if gates and not all(previous["ready"] for previous in gates.values()):
            status = "BLOCKED"
            reasons.insert(0, "A prerequisite release gate has not passed")
        elif not reasons:
            status = "PASS"
        elif gate == "A" or any(report["status"] == "FAIL" for report in evidence.values()):
            status = "FAIL"
        elif any(report["status"] == "BLOCKED" for report in evidence.values()):
            status = "BLOCKED"
        else:
            status = "UNVERIFIED"
        gates[gate] = {
            "name": f"Gate {gate} — {name}",
            "ready": status == "PASS",
            "status": status,
            "checks": checks,
            "evidence": evidence,
            "blocking_reasons": reasons,
        }

    if close_pools:
        close_all_pg_pools()
    return {"app_env": s.app_env, "auth_mode": s.auth_mode, "release_commit": commit, "gates": gates}
