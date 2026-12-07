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
    active_client_id: str = "darion_demo_realty"
    client_configs_dir: Path = Path("configs/clients")

    # Authentication & Multi-Tenant RBAC ("open" for dev preview, "enforced" for production)
    auth_mode: str = "open"
    auth_session_secret: str = ""
    auth_cookie_name: str = "irecep_session"
    auth_session_ttl_hours: int = 168
    bootstrap_superadmin_email: str = ""
    bootstrap_superadmin_password: str = ""

    # LiveKit & SIP
    livekit_url: str = ""
    livekit_api_key: str = ""
    livekit_api_secret: str = ""
    livekit_sip_trunk_uri: str = ""

    # Telephony
    telephony_provider: str = "plivo"
    plivo_auth_id: str = ""
    plivo_auth_token: str = ""
    plivo_did_number: str = ""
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

    # Google Calendar & OAuth (Per-Client "Sign in with Google")
    google_calendar_credentials_file: str = ""
    google_calendar_default_id: str = "primary"
    google_oauth_client_id: str = ""
    google_oauth_client_secret: str = ""
    google_oauth_redirect_uri: str = ""
    google_oauth_state_secret: str = ""
    google_tokens_dir: Path = Path("secrets/google_oauth")

    # Messaging (WhatsApp / SMS)
    messaging_provider: str = "dry_run"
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
