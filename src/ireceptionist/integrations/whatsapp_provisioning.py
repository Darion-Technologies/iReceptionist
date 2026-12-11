"""Meta WhatsApp Cloud API template syncing, bootstrapping, and webhook verification."""

from __future__ import annotations

import hashlib
import hmac
from typing import Any
from urllib.parse import quote

import httpx

from ireceptionist.settings import AppSettings

_META_GRAPH = "https://graph.facebook.com/v21.0"

STANDARD_META_TEMPLATES: tuple[dict[str, Any], ...] = (
    {
        "name": "irecep_visit_confirmed",
        "category": "UTILITY",
        "language": "en",
        "components": [
            {
                "type": "BODY",
                "text": (
                    "Hi {{1}}, your visit for {{2}} with {{3}} is confirmed for {{4}}. "
                    "Coordinator: {{5}} ({{6}}). Details: {{7}}"
                ),
                "example": {
                    "body_text": [
                        [
                            "Aarav",
                            "Sky Villas",
                            "Darion Realty",
                            "Tomorrow 11:00 AM",
                            "Kavya",
                            "+919800000001",
                            "https://ireceptionist.in/visit/123",
                        ]
                    ]
                },
            }
        ],
    },
    {
        "name": "irecep_agent_alert",
        "category": "UTILITY",
        "language": "en",
        "components": [
            {
                "type": "BODY",
                "text": (
                    "New booking for {{1}}: {{2}} ({{3}}) scheduled {{4}} on {{5}}. "
                    "Calendar/Manage: {{6}}"
                ),
                "example": {
                    "body_text": [
                        [
                            "Darion Realty",
                            "Aarav",
                            "+919876543210",
                            "Sky Villas",
                            "Tomorrow 11:00 AM",
                            "https://calendar.google.com",
                        ]
                    ]
                },
            }
        ],
    },
    {
        "name": "irecep_system_alert",
        "category": "UTILITY",
        "language": "en",
        "components": [
            {
                "type": "BODY",
                "text": "Notification: {{1}}",
                "example": {"body_text": [["Your visit reminder for tomorrow at 11:00 AM."]]},
            }
        ],
    },
    {
        "name": "irecep_otp_auth",
        "category": "AUTHENTICATION",
        "language": "en",
        "components": [
            {
                "type": "BODY",
                "add_security_recommendation": True,
            },
            {
                "type": "FOOTER",
                "code_expiration_minutes": 10,
            },
            {
                "type": "BUTTONS",
                "buttons": [
                    {
                        "type": "OTP",
                        "otp_type": "COPY_CODE",
                        "text": "Copy Code",
                    }
                ],
            },
        ],
    },
)


def verify_meta_webhook_signature(
    *,
    body_bytes: bytes,
    signature_header: str,
    app_secret: str,
) -> bool:
    """Verify Meta `X-Hub-Signature-256: sha256=<hex>` payload signature."""
    secret = (app_secret or "").strip()
    sig = (signature_header or "").strip()
    if not (secret and sig.startswith("sha256=")):
        return False
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, sig)


async def fetch_meta_templates(waba_id: str, access_token: str) -> list[dict[str, Any]]:
    """Fetch existing message templates and approval statuses from a Meta WABA."""
    clean_waba = (waba_id or "").strip()
    clean_tok = (access_token or "").strip()
    if not (clean_waba and clean_tok):
        raise ValueError("META_WHATSAPP_WABA_ID and META_WHATSAPP_ACCESS_TOKEN are required.")
    async with httpx.AsyncClient(timeout=12.0) as client:
        resp = await client.get(
            f"{_META_GRAPH}/{quote(clean_waba, safe='')}/message_templates",
            params={"fields": "name,status,category,language", "limit": 100},
            headers={"Authorization": f"Bearer {clean_tok}"},
        )
        resp.raise_for_status()
        data = resp.json() or {}
    return [
        {
            "name": str(t.get("name") or ""),
            "status": str(t.get("status") or ""),
            "category": str(t.get("category") or ""),
            "language": str(t.get("language") or ""),
        }
        for t in (data.get("data") or [])
        if t.get("name")
    ]


async def bootstrap_meta_templates(waba_id: str, access_token: str) -> dict[str, Any]:
    """Create any missing standard Utility & Authentication templates on Meta WABA."""
    existing = await fetch_meta_templates(waba_id, access_token)
    existing_names = {t["name"] for t in existing}
    created: list[str] = []
    skipped: list[str] = []
    errors: list[dict[str, str]] = []

    clean_waba = waba_id.strip()
    clean_tok = access_token.strip()
    async with httpx.AsyncClient(timeout=15.0) as client:
        for tpl in STANDARD_META_TEMPLATES:
            name = str(tpl["name"])
            if name in existing_names:
                skipped.append(name)
                continue
            resp = await client.post(
                f"{_META_GRAPH}/{quote(clean_waba, safe='')}/message_templates",
                headers={
                    "Authorization": f"Bearer {clean_tok}",
                    "Content-Type": "application/json",
                },
                json=tpl,
            )
            if resp.status_code < 400:
                created.append(name)
            else:
                try:
                    msg = str((resp.json().get("error") or {}).get("message") or resp.text[:250])
                except ValueError:
                    msg = resp.text[:250]
                errors.append({"name": name, "error": msg})
    return {
        "created": created,
        "skipped": skipped,
        "errors": errors,
        "templates": await fetch_meta_templates(waba_id, access_token),
    }


async def exchange_meta_embedded_signup_code(
    settings: AppSettings,
    *,
    code: str,
) -> str:
    """Exchange a Meta Embedded Signup OAuth code for a long-lived WABA token."""
    app_id = settings.meta_whatsapp_app_id.strip()
    app_secret = settings.meta_whatsapp_app_secret.strip()
    if not (app_id and app_secret and code.strip()):
        raise ValueError("META_WHATSAPP_APP_ID, META_WHATSAPP_APP_SECRET, and code are required.")
    async with httpx.AsyncClient(timeout=12.0) as client:
        resp = await client.get(
            f"{_META_GRAPH}/oauth/access_token",
            params={
                "client_id": app_id,
                "client_secret": app_secret,
                "code": code.strip(),
            },
        )
        resp.raise_for_status()
        token = str((resp.json() or {}).get("access_token") or "").strip()
    if not token:
        raise ValueError("Meta OAuth did not return an access_token.")
    return token
