"""Pytest fixtures ensuring tests never leak live `.env` provider credentials."""

from __future__ import annotations

import pytest

_ISOLATED_ENV_PREFIXES = (
    "CASHFREE_",
    "MERCHANT_",
    "MSG91_",
    "META_WHATSAPP_",
    "CREDENTIAL_ENCRYPTION_",
    "TWILIO_",
    "GUPSHUP_",
    "PLIVO_",
    "EXOTEL_",
    "GOOGLE_OAUTH_",
    "LIVEKIT_",
    "SARVAM_",
    "DEEPGRAM_",
    "GROQ_",
    "OPENAI_",
    "CARTESIA_",
    "ELEVEN_",
    "SMTP_",
)


@pytest.fixture(autouse=True)
def _isolate_messaging_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Strip external `.env` provider keys and disable implicit `.env` loading in tests."""
    import os

    from ireceptionist.settings import AppSettings, get_settings

    for key in list(os.environ):
        if key.startswith(_ISOLATED_ENV_PREFIXES):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("MESSAGING_PROVIDER", "dry_run")
    monkeypatch.setenv("OTP_PROVIDER", "")
    monkeypatch.setitem(AppSettings.model_config, "env_file", None)
    get_settings.cache_clear()
