"""Application environment settings."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class AppSettings(BaseSettings):
    """Runtime settings loaded from environment variables and `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    log_level: str = "INFO"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    public_base_url: str = ""
    active_client_id: str = "darion_demo_realty"
    client_configs_dir: Path = Path("configs/clients")

    # Authentication & Multi-Tenant RBAC ("open" for dev preview, "enforced" for production)
    auth_mode: str = "open"
    auth_session_secret: str = ""
    credential_encryption_key: str = ""
    did_quarantine_hours: int = 24
    auth_cookie_name: str = "irecep_session"
    auth_session_ttl_hours: int = 168
    bootstrap_superadmin_email: str = ""
    bootstrap_superadmin_password: str = ""
    demo_token_rate_limit_per_min: int = 12
    booking_rate_limit_per_min: int = 10
    signup_rate_limit_per_min: int = 5
    trust_proxy_headers: bool = False
    cors_allow_origins: str = ""
    billing_sweep_interval_seconds: int = 3600

    # Transactional Email (Optional SMTP for password resets / billing alerts)
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "noreply@ireceptionist.in"

    # LiveKit & SIP
    livekit_cloud_project: str = ""
    livekit_session_token: str = ""
    recording_bucket: str = ""
    recording_directory: Path = Path("data/private-recordings")
    call_connections_enabled: bool = False
    livekit_url: str = ""
    livekit_api_key: str = ""
    livekit_api_secret: str = ""
    livekit_sip_trunk_uri: str = ""
    livekit_num_idle_processes: int = 2
    livekit_agent_name: str = ""

    # Telephony
    telephony_provider: str = "plivo"
    plivo_auth_id: str = ""
    plivo_auth_token: str = ""
    plivo_did_number: str = ""
    plivo_sms_from: str = ""
    outbound_call_start_hour: int = 9
    outbound_call_end_hour: int = 21
    outbound_default_time_limit_seconds: int = 600
    exotel_account_sid: str = ""
    exotel_api_key: str = ""
    exotel_api_token: str = ""
    exotel_did_number: str = ""

    # AI & Speech Pipeline
    stt_provider: str = "deepgram"
    deepgram_api_key: str = ""

    llm_provider: str = "groq"
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"

    tts_provider: str = "sarvam"
    sarvam_api_key: str = ""
    sarvam_llm_model: str = "sarvam-105b-conversations"
    cartesia_api_key: str = ""
    eleven_api_key: str = ""

    # Storage (PostgreSQL / Supabase / SQLite dev fallback)
    database_url: str = ""
    sqlite_db_path: Path = Path("data/ireceptionist.db")
    supabase_url: str = ""
    supabase_service_role_key: str = ""

    # Google Calendar & Per-Client Sign-In (OAuth 2.0 Web App)
    google_calendar_credentials_file: str = ""
    google_calendar_default_id: str = "primary"
    google_oauth_client_id: str = ""
    google_oauth_client_secret: str = ""
    google_oauth_redirect_uri: str = ""
    google_oauth_state_secret: str = ""
    google_tokens_dir: Path = Path("secrets/google_oauth")

    # Billing, Direct UPI, Cashfree Payment Gateway & GST Invoicing
    merchant_upi_id: str = ""
    merchant_upi_name: str = ""
    merchant_alert_phone: str = ""
    cashfree_app_id: str = ""
    cashfree_secret_key: str = ""
    cashfree_env: str = "sandbox"
    cashfree_api_version: str = "2026-01-01"
    cashfree_checkout_url: str = ""
    cashfree_return_url: str = ""
    supplier_legal_name: str = "Darion Technologies"
    supplier_gstin: str = ""
    supplier_state_code: str = "36"

    # Messaging (WhatsApp / SMS / OTP)
    messaging_provider: str = "dry_run"
    otp_provider: str = ""
    otp_channel_order: str = "whatsapp,sms"
    otp_allowed_countries: str = "IN"
    whatsapp_shared_daily_cap: int = 250
    meta_whatsapp_app_id: str = ""
    meta_whatsapp_app_secret: str = ""
    meta_whatsapp_waba_id: str = ""
    meta_whatsapp_phone_number_id: str = ""
    meta_whatsapp_access_token: str = ""
    meta_whatsapp_verify_token: str = ""
    meta_whatsapp_embedded_signup_config_id: str = ""
    whatsapp_brochure_kms_key_id: str = ""
    whatsapp_brochure_s3_bucket: str = ""
    whatsapp_brochure_post_call_secret: str = ""
    whatsapp_brochure_graph_version: str = "v21.0"
    meta_whatsapp_visit_template: str = "irecep_visit_confirmed"
    meta_whatsapp_agent_template: str = "irecep_agent_alert"
    meta_whatsapp_alert_template: str = "irecep_system_alert"
    meta_whatsapp_otp_template: str = "irecep_otp_auth"
    meta_whatsapp_language_code: str = "en"
    msg91_auth_key: str = ""
    msg91_otp_template_id: str = ""
    msg91_otp_expiry_minutes: int = 10
    msg91_sms_template_id: str = ""
    msg91_sms_agent_template_id: str = ""
    msg91_sms_alert_template_id: str = ""
    msg91_whatsapp_integrated_number: str = ""
    msg91_whatsapp_visit_template: str = ""
    msg91_whatsapp_agent_template: str = ""
    msg91_whatsapp_alert_template: str = ""
    msg91_whatsapp_brochure_template: str = ""
    msg91_whatsapp_brochure_url: str = ""
    msg91_whatsapp_brochure_filename: str = "brochure.pdf"
    msg91_whatsapp_otp_template: str = ""
    msg91_whatsapp_otp_copy_button: bool = False
    msg91_whatsapp_language_code: str = "en"
    msg91_whatsapp_visit_vars: str = ""
    msg91_whatsapp_agent_vars: str = ""
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_whatsapp_from: str = ""
    twilio_sms_from: str = ""
    gupshup_api_key: str = ""
    gupshup_app_name: str = ""
    gupshup_source_number: str = ""


@lru_cache(maxsize=1)
def get_settings() -> AppSettings:
    """Return cached application settings instance."""
    return AppSettings()


def resolve_runtime_storage_args(settings: AppSettings) -> tuple[str, str]:
    """Enforce PostgreSQL outside `APP_ENV=test`; return `(database_url, sqlite_path)`."""
    db_url = settings.database_url.strip()
    if db_url:
        if not db_url.lower().startswith(("postgresql://", "postgres://")):
            raise RuntimeError("DATABASE_URL must be a valid PostgreSQL connection string.")
        return db_url, ""
    if settings.app_env.lower() == "test":
        return "", ""
    raise RuntimeError(
        "PostgreSQL DATABASE_URL is required (SQLite/memory fallback is disabled outside APP_ENV=test)."
    )
