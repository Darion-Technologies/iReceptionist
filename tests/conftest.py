"""Pytest fixtures ensuring tests never leak live `.env` messaging/OTP providers."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _isolate_messaging_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Default messaging and OTP providers to `dry_run` unless explicitly overridden."""
    monkeypatch.setenv("MESSAGING_PROVIDER", "dry_run")
    monkeypatch.setenv("OTP_PROVIDER", "")
