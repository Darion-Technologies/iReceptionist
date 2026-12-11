"""Phase 35: Non-destructive Release Acceptance Gate evaluator (Gates A-C)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ireceptionist.integrations.cashfree_client import (
    is_cashfree_configured,
    is_direct_upi_configured,
)
from ireceptionist.integrations.pg_pool import (
    check_pg_health,
    close_all_pg_pools,
    pg_connection,
)
from ireceptionist.settings import AppSettings, get_settings


def _check_pg_role_is_least_privilege(dsn: str) -> tuple[bool, str]:
    if not dsn.strip():
        return False, "DATABASE_URL not configured"
    try:
        with pg_connection(dsn) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT current_user, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
            )
            row = cur.fetchone()
            if not row:
                return False, "Could not inspect current database role"
            username, is_super, bypass_rls = row[0], bool(row[1]), bool(row[2])
            if is_super or bypass_rls:
                return (
                    False,
                    f"Connected role {username!r} has SUPERUSER/BYPASSRLS; use a role inheriting irecep_app in production",
                )
            return True, f"Least-privilege role {username!r} obeys FORCE ROW LEVEL SECURITY"
    except Exception as exc:  # noqa: BLE001 - diagnostic report
        return False, f"PostgreSQL connection failed: {type(exc).__name__}"


def evaluate_release_gates(
    settings: AppSettings | None = None,
    *,
    close_pools: bool = False,
) -> dict[str, Any]:
    """Inspect real runtime configuration and workspace state across Release Gates A, B, and C."""
    s = settings or get_settings()
    root = Path(__file__).resolve().parents[2]

    migration_files = sorted((root / "migrations").glob("0*.sql"))
    frontend_dist_ok = (root / "sarvam-ui" / "dist" / "index.html").is_file()
    ci_exists = (root / ".github" / "workflows" / "ci.yml").is_file()
    backup_script_exists = (root / "scripts" / "backup_restore_verify.py").is_file()

    secret_ok = len(s.auth_session_secret.strip()) >= 24
    pg_ok = bool(s.database_url.strip()) and check_pg_health(s.database_url)
    rls_role_ok, rls_detail = (
        _check_pg_role_is_least_privilege(s.database_url)
        if pg_ok
        else (False, "PostgreSQL unavailable")
    )

    has_telephony = bool(s.plivo_auth_token.strip() or s.exotel_api_token.strip())
    has_livekit = bool(
        s.livekit_url.strip()
        and s.livekit_api_key.strip()
        and s.livekit_api_secret.strip()
        and s.livekit_sip_trunk_uri.strip()
    )
    has_speech = bool(
        (s.sarvam_api_key.strip() or s.deepgram_api_key.strip())
        and (s.groq_api_key.strip() or s.openai_api_key.strip())
    )
    msg_provider = s.messaging_provider.strip().lower()
    has_messaging = msg_provider != "dry_run" and bool(
        (msg_provider == "twilio" and s.twilio_account_sid.strip() and s.twilio_auth_token.strip())
        or (msg_provider == "gupshup" and s.gupshup_api_key.strip())
        or (
            msg_provider == "plivo"
            and s.plivo_auth_id.strip()
            and s.plivo_auth_token.strip()
            and (s.plivo_sms_from.strip() or s.plivo_did_number.strip())
        )
        or (
            msg_provider == "msg91"
            and s.msg91_auth_key.strip()
            and (
                s.msg91_sms_template_id.strip()
                or s.msg91_otp_template_id.strip()
                or (
                    s.msg91_whatsapp_integrated_number.strip()
                    and (
                        s.msg91_whatsapp_visit_template.strip()
                        or s.msg91_whatsapp_alert_template.strip()
                    )
                )
            )
        )
        or (
            msg_provider == "meta_cloud"
            and s.meta_whatsapp_phone_number_id.strip()
            and s.meta_whatsapp_access_token.strip()
        )
        or (
            msg_provider not in {"twilio", "gupshup", "plivo", "msg91", "meta_cloud"}
            and (s.twilio_account_sid.strip() or s.gupshup_api_key.strip())
        )
    )
    has_cashfree = is_cashfree_configured(s)
    has_direct_upi = is_direct_upi_configured(s)
    has_billing_payment = has_cashfree or has_direct_upi
    has_google_oauth = bool(
        s.google_oauth_client_id.strip() and s.google_oauth_client_secret.strip()
    )
    prod_flags_ok = s.app_env.lower() == "production" and s.auth_mode.lower() == "enforced"

    gate_a = {
        "name": "Gate A — Engineering Baseline",
        "ready": bool(
            len(migration_files) >= 9 and frontend_dist_ok and ci_exists and backup_script_exists
        ),
        "checks": {
            "migrations_count": len(migration_files),
            "frontend_dist_built": frontend_dist_ok,
            "ci_workflow_present": ci_exists,
            "backup_script_present": backup_script_exists,
        },
    }

    gate_b = {
        "name": "Gate B — Secure Demonstration",
        "ready": bool(gate_a["ready"] and frontend_dist_ok),
        "checks": {
            "session_secret_configured": secret_ok,
            "postgres_connected": pg_ok,
            "least_privilege_rls_role": rls_role_ok,
            "rls_role_detail": rls_detail,
        },
    }

    pilot_checks = {
        "app_env_production_and_auth_enforced": prod_flags_ok,
        "session_secret_strong": secret_ok,
        "postgres_healthy": pg_ok,
        "least_privilege_rls_role": rls_role_ok,
        "telephony_webhook_secret_configured": has_telephony,
        "livekit_sip_configured": has_livekit,
        "speech_and_llm_configured": has_speech,
        "google_oauth_configured": has_google_oauth,
        "live_messaging_configured": has_messaging,
        "credential_encryption_ready": len((s.credential_encryption_key or s.auth_session_secret).strip()) >= 16,
        "billing_payment_ready": has_billing_payment,
        "public_base_url_configured": bool(s.public_base_url.strip().startswith("https://")),
    }
    gate_c = {
        "name": "Gate C — Controlled Paying Pilot",
        "ready": all(pilot_checks.values()),
        "checks": pilot_checks,
        "payment_modes": {
            "direct_upi_ready": has_direct_upi,
            "cashfree_pg_ready": has_cashfree,
        },
        "rls_role_detail": rls_detail,
    }
    if close_pools:
        close_all_pg_pools()
    return {
        "app_env": s.app_env,
        "auth_mode": s.auth_mode,
        "gates": {"A": gate_a, "B": gate_b, "C": gate_c},
    }
