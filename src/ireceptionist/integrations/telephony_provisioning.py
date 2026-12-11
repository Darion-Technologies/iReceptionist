"""Plivo DID pool sync, purchase, webhook binding, test calls, and LiveKit SIP health."""

from __future__ import annotations

import base64
from typing import Any
from urllib.parse import quote

import httpx

from ireceptionist.integrations.telephony_storage import (
    TelephonyNumberRecord,
    TelephonyStorage,
    format_e164,
)
from ireceptionist.settings import AppSettings

_PLIVO_API = "https://api.plivo.com/v1/Account"
_DEFAULT_APP_NAME = "iReceptionist Inbound SIP"


class PlivoProvisioningError(RuntimeError):
    """Raised when Plivo carrier API operations fail or credentials are missing."""


def _plivo_headers(settings: AppSettings) -> tuple[str, dict[str, str]]:
    aid = settings.plivo_auth_id.strip()
    tok = settings.plivo_auth_token.strip()
    if not (aid and tok):
        raise PlivoProvisioningError("PLIVO_AUTH_ID and PLIVO_AUTH_TOKEN are required.")
    auth = base64.b64encode(f"{aid}:{tok}".encode()).decode("ascii")
    return quote(aid, safe=""), {
        "Authorization": f"Basic {auth}",
        "Content-Type": "application/json",
    }


def _target_plivo_answer_url(settings: AppSettings) -> str:
    base = settings.public_base_url.strip().rstrip("/")
    return f"{base}/telephony/plivo/inbound" if base else ""


async def ensure_plivo_inbound_app(settings: AppSettings) -> str:
    """Find or create the single platform Plivo Application pointing to `/telephony/plivo/inbound`."""
    aid, headers = _plivo_headers(settings)
    answer_url = _target_plivo_answer_url(settings)
    if not answer_url:
        raise PlivoProvisioningError("PUBLIC_BASE_URL must be configured to bind Plivo webhooks.")

    async with httpx.AsyncClient(timeout=12.0) as client:
        list_resp = await client.get(f"{_PLIVO_API}/{aid}/Application/", headers=headers)
        list_resp.raise_for_status()
        apps = (list_resp.json() or {}).get("objects") or []
        for app_obj in apps:
            if str(app_obj.get("app_name") or "").strip() == _DEFAULT_APP_NAME:
                app_id = str(app_obj.get("app_id") or "")
                if app_id and str(app_obj.get("answer_url") or "").strip() != answer_url:
                    await client.post(
                        f"{_PLIVO_API}/{aid}/Application/{quote(app_id, safe='')}/",
                        headers=headers,
                        json={"answer_url": answer_url, "answer_method": "POST"},
                    )
                return app_id

        create_resp = await client.post(
            f"{_PLIVO_API}/{aid}/Application/",
            headers=headers,
            json={
                "app_name": _DEFAULT_APP_NAME,
                "answer_url": answer_url,
                "answer_method": "POST",
                "default_app": False,
            },
        )
        create_resp.raise_for_status()
        return str((create_resp.json() or {}).get("app_id") or "")


async def sync_plivo_numbers(
    settings: AppSettings,
    telephony_store: TelephonyStorage,
    *,
    bind_webhook: bool = True,
) -> dict[str, Any]:
    """Pull all owned Plivo numbers into `telephony_numbers` and bind the platform Answer URL."""
    aid, headers = _plivo_headers(settings)
    app_id = ""
    if bind_webhook and _target_plivo_answer_url(settings):
        app_id = await ensure_plivo_inbound_app(settings)

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(f"{_PLIVO_API}/{aid}/Number/", headers=headers)
        resp.raise_for_status()
        objects = (resp.json() or {}).get("objects") or []

        to_sync: list[dict[str, Any]] = []
        bound_count = 0
        for obj in objects:
            raw_num = str(obj.get("number") or "").strip()
            if not raw_num:
                continue
            e164 = format_e164(raw_num)
            current_app = str(obj.get("application") or "")
            if app_id and app_id not in current_app:
                await client.post(
                    f"{_PLIVO_API}/{aid}/Number/{quote(raw_num, safe='')}/",
                    headers=headers,
                    json={"app_id": app_id},
                )
                bound_count += 1
            to_sync.append(
                {
                    "e164_number": e164,
                    "provider": "plivo",
                    "provider_number_id": raw_num,
                    "country": str(obj.get("country") or "IN").upper()[:2] or "IN",
                    "city": str(obj.get("region") or obj.get("city") or "").strip(),
                    "monthly_cost_inr": float(obj.get("monthly_rental_rate") or 0.0),
                    "capabilities": {
                        "voice": bool(obj.get("voice_enabled", True)),
                        "sms": bool(obj.get("sms_enabled", False)),
                    },
                }
            )

    summary = telephony_store.sync_numbers(to_sync)
    return {
        **summary,
        "app_id": app_id,
        "bound_webhooks": bound_count,
    }


async def search_plivo_available_numbers(
    settings: AppSettings,
    *,
    country_iso: str = "IN",
    pattern: str = "",
    region: str = "",
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Search rentable Plivo numbers by country, prefix/pattern, or city/region."""
    aid, headers = _plivo_headers(settings)
    params: dict[str, Any] = {
        "country_iso": (country_iso or "IN").upper(),
        "type": "local",
        "services": "voice",
        "limit": max(1, min(limit, 50)),
    }
    if pattern.strip():
        params["pattern"] = pattern.strip()
    if region.strip():
        params["region"] = region.strip()

    async with httpx.AsyncClient(timeout=12.0) as client:
        resp = await client.get(f"{_PLIVO_API}/{aid}/PhoneNumber/", headers=headers, params=params)
        resp.raise_for_status()
        objects = (resp.json() or {}).get("objects") or []
    return [
        {
            "e164_number": format_e164(str(o.get("number") or "")),
            "raw_number": str(o.get("number") or ""),
            "region": str(o.get("region") or ""),
            "type": str(o.get("type") or "local"),
            "monthly_rental_rate": str(o.get("monthly_rental_rate") or ""),
            "voice_enabled": bool(o.get("voice_enabled", True)),
            "sms_enabled": bool(o.get("sms_enabled", False)),
        }
        for o in objects
        if o.get("number")
    ]


async def buy_and_bind_plivo_number(
    settings: AppSettings,
    telephony_store: TelephonyStorage,
    *,
    number: str,
    city: str = "",
) -> TelephonyNumberRecord:
    """Rent a Plivo phone number, bind the platform Answer URL, and add it to the DID pool."""
    aid, headers = _plivo_headers(settings)
    clean_num = "".join(ch for ch in number.strip() if ch.isdigit())
    if not clean_num:
        raise PlivoProvisioningError(f"Invalid number to purchase: {number!r}")

    app_id = await ensure_plivo_inbound_app(settings) if _target_plivo_answer_url(settings) else ""
    body: dict[str, Any] = {}
    if app_id:
        body["app_id"] = app_id

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            f"{_PLIVO_API}/{aid}/PhoneNumber/{quote(clean_num, safe='')}/",
            headers=headers,
            json=body,
        )
        resp.raise_for_status()

    e164 = format_e164(clean_num)
    telephony_store.sync_numbers(
        [
            {
                "e164_number": e164,
                "provider": "plivo",
                "provider_number_id": clean_num,
                "country": "IN",
                "city": city.strip(),
                "capabilities": {"voice": True, "sms": False},
            }
        ]
    )
    rec = telephony_store.get_number(e164)
    assert rec is not None
    return rec


async def place_plivo_outbound_call(
    settings: AppSettings,
    *,
    outbound_id: str,
    to_phone: str,
    from_did: str,
    time_limit: int = 600,
) -> dict[str, Any]:
    """Place an outbound AI voice call via Plivo's Call API pointing to `/telephony/plivo/outbound/{id}`."""
    aid, headers = _plivo_headers(settings)
    base = settings.public_base_url.strip().rstrip("/")
    if not base:
        raise PlivoProvisioningError("PUBLIC_BASE_URL must be configured to place outbound calls.")
    oid = quote(outbound_id.strip(), safe="")
    if not oid:
        raise PlivoProvisioningError("outbound_id is required to place an outbound call.")

    answer_url = f"{base}/telephony/plivo/outbound/{oid}"
    status_url = f"{base}/telephony/plivo/outbound/{oid}/status"
    src = format_e164(from_did)
    dst = format_e164(to_phone)
    safe_limit = max(30, min(int(time_limit), 3600))

    async with httpx.AsyncClient(timeout=12.0) as client:
        resp = await client.post(
            f"{_PLIVO_API}/{aid}/Call/",
            headers=headers,
            json={
                "from": src,
                "to": dst,
                "answer_url": answer_url,
                "answer_method": "POST",
                "ring_url": status_url,
                "ring_method": "POST",
                "hangup_url": status_url,
                "hangup_method": "POST",
                "time_limit": safe_limit,
            },
        )
        resp.raise_for_status()
        data = resp.json() or {}
    return {
        "initiated": True,
        "outbound_id": outbound_id,
        "from_did": src,
        "to_phone": dst,
        "request_uuid": str(data.get("request_uuid") or ""),
    }


async def trigger_plivo_test_call(
    settings: AppSettings,
    *,
    to_phone: str,
    from_did: str,
    outbound_id: str = "",
) -> dict[str, Any]:
    """Place a quick verification call from the tenant's DID to `to_phone`."""
    if outbound_id.strip():
        return await place_plivo_outbound_call(
            settings,
            outbound_id=outbound_id.strip(),
            to_phone=to_phone,
            from_did=from_did,
            time_limit=120,
        )

    aid, headers = _plivo_headers(settings)
    answer_url = _target_plivo_answer_url(settings)
    if not answer_url:
        raise PlivoProvisioningError("PUBLIC_BASE_URL must be configured to place a live test call.")

    src = format_e164(from_did)
    dst = format_e164(to_phone)
    async with httpx.AsyncClient(timeout=12.0) as client:
        resp = await client.post(
            f"{_PLIVO_API}/{aid}/Call/",
            headers=headers,
            json={
                "from": src,
                "to": dst,
                "answer_url": answer_url,
                "answer_method": "POST",
                "time_limit": 120,
            },
        )
        resp.raise_for_status()
        data = resp.json() or {}
    return {
        "initiated": True,
        "from_did": src,
        "to_phone": dst,
        "request_uuid": str(data.get("request_uuid") or ""),
    }


async def check_livekit_sip_health(settings: AppSettings) -> dict[str, Any]:
    """Check LiveKit credentials and inspect configured inbound SIP trunks."""
    if not (settings.livekit_url.strip() and settings.livekit_api_key.strip() and settings.livekit_api_secret.strip()):
        return {
            "ok": False,
            "sip_trunk_uri": settings.livekit_sip_trunk_uri,
            "trunks_count": 0,
            "detail": "LIVEKIT_URL, LIVEKIT_API_KEY, and LIVEKIT_API_SECRET are required.",
        }
    try:
        from livekit import api as livekit_api

        lk = livekit_api.LiveKitAPI(
            url=settings.livekit_url.strip(),
            api_key=settings.livekit_api_key.strip(),
            api_secret=settings.livekit_api_secret.strip(),
        )
        try:
            trunks = await lk.sip.list_inbound_trunk(livekit_api.ListSIPInboundTrunkRequest())
            rules = await lk.sip.list_dispatch_rule(livekit_api.ListSIPDispatchRuleRequest())
            trunk_items = list(getattr(trunks, "items", []) or [])
            rule_items = list(getattr(rules, "items", []) or [])
        finally:
            await lk.aclose()
        return {
            "ok": bool(settings.livekit_sip_trunk_uri.strip()) and len(trunk_items) > 0,
            "sip_trunk_uri": settings.livekit_sip_trunk_uri,
            "trunks_count": len(trunk_items),
            "dispatch_rules_count": len(rule_items),
            "detail": (
                f"LiveKit SIP active ({len(trunk_items)} inbound trunk(s), {len(rule_items)} dispatch rule(s))."
            ),
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "sip_trunk_uri": settings.livekit_sip_trunk_uri,
            "trunks_count": 0,
            "detail": f"LiveKit SIP check failed: {type(exc).__name__}",
        }
