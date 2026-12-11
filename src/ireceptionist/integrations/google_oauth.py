"""Per-client Google OAuth 2.0 helpers for one-click Calendar Connect."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx

from ireceptionist.settings import AppSettings

_LOGGER = logging.getLogger(__name__)

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"
GOOGLE_PRIMARY_CAL_URL = "https://www.googleapis.com/calendar/v3/calendars/primary"
GOOGLE_CALENDAR_SCOPES = (
    "https://www.googleapis.com/auth/calendar "
    "https://www.googleapis.com/auth/userinfo.email"
)
_STATE_TTL_SECONDS = 900
_EPHEMERAL_DEV_STATE_SECRET = secrets.token_hex(32)


def is_google_oauth_configured(settings: AppSettings) -> bool:
    """Return True when Google OAuth web client credentials are configured."""
    return bool(
        settings.google_oauth_client_id.strip()
        and settings.google_oauth_client_secret.strip()
    )


def _state_secret(settings: AppSettings) -> str:
    configured = (
        settings.google_oauth_state_secret.strip()
        or settings.auth_session_secret.strip()
        or settings.google_oauth_client_secret.strip()
        or settings.livekit_api_secret.strip()
    )
    if configured:
        return configured
    if settings.app_env.lower() == "production":
        raise RuntimeError(
            "GOOGLE_OAUTH_STATE_SECRET or AUTH_SESSION_SECRET must be set in production."
        )
    return _EPHEMERAL_DEV_STATE_SECRET


def generate_pkce_pair() -> tuple[str, str]:
    """Generate an RFC 7636 S256 `(code_verifier, code_challenge)` pair."""
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return verifier, challenge


def _pkce_xor(data: bytes, secret: str, ts: int) -> bytes:
    mask_seed = hashlib.sha256(f"pkce:{secret}:{ts}".encode()).digest()
    stream = (mask_seed * ((len(data) // len(mask_seed)) + 1))[: len(data)]
    return bytes(a ^ b for a, b in zip(data, stream, strict=True))


def create_signed_state(
    client_id: str,
    return_to: str,
    settings: AppSettings,
    *,
    pkce_verifier: str = "",
) -> str:
    """Create a short-lived HMAC-signed OAuth state token bound to a client tenant."""
    safe_return = return_to if return_to.startswith("/") else f"/client/{client_id}"
    ts = int(time.time())
    payload: dict[str, Any] = {
        "client_id": client_id,
        "return_to": safe_return,
        "ts": ts,
    }
    if pkce_verifier:
        masked = _pkce_xor(pkce_verifier.encode("ascii"), _state_secret(settings), ts)
        payload["cv"] = base64.urlsafe_b64encode(masked).decode("ascii").rstrip("=")
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(
        _state_secret(settings).encode("utf-8"),
        b64.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    return f"{b64}.{sig}"


def verify_signed_state_with_pkce(state: str, settings: AppSettings) -> tuple[str, str, str]:
    """Validate an OAuth state token and return `(client_id, return_to, pkce_verifier)`."""
    if "." not in state:
        raise ValueError("Malformed OAuth state parameter.")
    b64, sig = state.split(".", 1)
    expected = hmac.new(
        _state_secret(settings).encode("utf-8"),
        b64.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(sig, expected):
        raise ValueError("Invalid OAuth state signature.")
    padded = b64 + "=" * (-len(b64) % 4)
    try:
        payload = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
    except (ValueError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError("Corrupted OAuth state payload.") from exc

    ts = int(payload.get("ts", 0))
    if abs(int(time.time()) - ts) > _STATE_TTL_SECONDS:
        raise ValueError("OAuth session expired. Please click Sign in with Google again.")
    client_id = str(payload.get("client_id", "")).strip()
    if not client_id:
        raise ValueError("Missing client_id in OAuth state.")
    return_to = str(payload.get("return_to", f"/client/{client_id}"))
    if not return_to.startswith("/"):
        return_to = f"/client/{client_id}"
    pkce_verifier = ""
    raw_cv = str(payload.get("cv", "")).strip()
    if raw_cv:
        cv_padded = raw_cv + "=" * (-len(raw_cv) % 4)
        masked = base64.urlsafe_b64decode(cv_padded)
        pkce_verifier = _pkce_xor(masked, _state_secret(settings), ts).decode("ascii")
    return client_id, return_to, pkce_verifier


def verify_signed_state(state: str, settings: AppSettings) -> tuple[str, str]:
    """Validate an OAuth state token and return `(client_id, return_to)`."""
    client_id, return_to, _ = verify_signed_state_with_pkce(state, settings)
    return client_id, return_to


def build_google_auth_url(
    *,
    client_id: str,
    redirect_uri: str,
    state: str,
    login_hint: str = "",
    code_challenge: str = "",
) -> str:
    """Build Google's OAuth 2.0 consent URL requesting offline refresh tokens."""
    params: dict[str, str] = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": GOOGLE_CALENDAR_SCOPES,
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
    }
    if login_hint and "@" in login_hint:
        params["login_hint"] = login_hint
    if code_challenge:
        params["code_challenge"] = code_challenge
        params["code_challenge_method"] = "S256"
    return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"


def build_google_login_url(
    *,
    client_id: str,
    redirect_uri: str,
    state: str,
    code_challenge: str = "",
) -> str:
    """Build lightweight Google OAuth SSO URL (`openid email profile`)."""
    params: dict[str, str] = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "prompt": "select_account",
        "state": state,
    }
    if code_challenge:
        params["code_challenge"] = code_challenge
        params["code_challenge_method"] = "S256"
    return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"


async def exchange_login_code(
    *,
    code: str,
    redirect_uri: str,
    settings: AppSettings,
    code_verifier: str = "",
) -> dict[str, Any]:
    """Exchange Google SSO code for user email, name, verification status, and subject ID."""
    form_data = {
        "code": code,
        "client_id": settings.google_oauth_client_id.strip(),
        "client_secret": settings.google_oauth_client_secret.strip(),
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    }
    if code_verifier:
        form_data["code_verifier"] = code_verifier
    async with httpx.AsyncClient(timeout=15.0) as client:
        token_resp = await client.post(GOOGLE_TOKEN_URL, data=form_data)
        token_resp.raise_for_status()
        access_token = str(token_resp.json().get("access_token", ""))
        user_resp = await client.get(
            GOOGLE_USERINFO_URL,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        user_resp.raise_for_status()
        info = user_resp.json()
        return {
            "email": str(info.get("email", "")).strip().lower(),
            "name": str(info.get("name", "")).strip(),
            "sub": str(info.get("id", "")).strip(),
            "email_verified": bool(info.get("verified_email", False)),
        }


async def exchange_code_for_credentials(
    *,
    code: str,
    redirect_uri: str,
    settings: AppSettings,
    code_verifier: str = "",
) -> tuple[dict[str, Any], str]:
    """Exchange an OAuth authorization code for authorized-user JSON and email."""
    form_data = {
        "code": code,
        "client_id": settings.google_oauth_client_id.strip(),
        "client_secret": settings.google_oauth_client_secret.strip(),
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    }
    if code_verifier:
        form_data["code_verifier"] = code_verifier
    async with httpx.AsyncClient(timeout=15.0) as client:
        token_resp = await client.post(
            GOOGLE_TOKEN_URL,
            data=form_data,
        )
        token_resp.raise_for_status()
        tokens = token_resp.json()

        access_token = str(tokens.get("access_token", ""))
        email = ""
        if access_token:
            headers = {"Authorization": f"Bearer {access_token}"}
            try:
                user_resp = await client.get(GOOGLE_USERINFO_URL, headers=headers)
                if user_resp.status_code == 200:
                    email = str(user_resp.json().get("email", "")).strip()
            except (httpx.HTTPError, ValueError):
                _LOGGER.debug("Skipping Google userinfo email lookup", exc_info=True)
            if not email:
                try:
                    cal_resp = await client.get(GOOGLE_PRIMARY_CAL_URL, headers=headers)
                    if cal_resp.status_code == 200:
                        email = str(cal_resp.json().get("id", "")).strip()
                except (httpx.HTTPError, ValueError):
                    _LOGGER.debug("Skipping Google primary calendar email lookup", exc_info=True)

    scopes_raw = str(tokens.get("scope", GOOGLE_CALENDAR_SCOPES)).split()
    creds_payload: dict[str, Any] = {
        "token": access_token,
        "refresh_token": tokens.get("refresh_token", ""),
        "token_uri": GOOGLE_TOKEN_URL,
        "client_id": settings.google_oauth_client_id.strip(),
        "client_secret": settings.google_oauth_client_secret.strip(),
        "scopes": scopes_raw or GOOGLE_CALENDAR_SCOPES.split(),
        "connected_email": email or "primary",
    }
    return creds_payload, (email or "primary")


def save_client_oauth_credentials(
    tokens_dir: Path, client_id: str, creds_payload: dict[str, Any]
) -> Path:
    """Persist per-client OAuth authorized-user JSON safely under `tokens_dir`."""
    tokens_dir.mkdir(parents=True, exist_ok=True)
    safe_name = "".join(ch if (ch.isalnum() or ch in ("_", "-")) else "_" for ch in client_id)
    target = tokens_dir / f"{safe_name}.json"
    target.write_text(json.dumps(creds_payload, indent=2), encoding="utf-8")
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass
    return target


def read_connected_google_email(creds_file: str) -> str:
    """Best-effort read of `connected_email` / `client_email` from a client's credential file."""
    if not creds_file:
        return ""
    path = Path(creds_file)
    if not path.is_file():
        return ""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return str(data.get("connected_email") or data.get("client_email") or "").strip()
    except (OSError, json.JSONDecodeError, ValueError, TypeError):
        return ""
