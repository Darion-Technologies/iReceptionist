"""FastAPI routes for the Superadmin & Client Portal API Integrations Hub."""

from __future__ import annotations

import time
from typing import Any, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ireceptionist.api.auth_routes import (
    AuthStorageDep,
    SessionCtxDep,
    _require_client_admin,
    require_client_access,
    require_superadmin,
)
from ireceptionist.api.deps import (
    SettingsDep,
    validate_client_config_security,
)
from ireceptionist.api.rate_limit import get_client_ip
from ireceptionist.config import (
    ClientConfigNotFoundError,
    DuplicateDIDError,
    list_client_configs,
    load_client_config,
    save_client_config,
    validate_unique_did,
)
from ireceptionist.integrations.calendar import CalendarService
from ireceptionist.integrations.google_oauth import (
    is_google_oauth_configured,
    read_connected_google_email,
)
from ireceptionist.integrations.messaging import validate_outbound_webhook_url
from ireceptionist.integrations.registry import (
    PROVIDER_BY_ID,
    build_admin_integrations_snapshot,
    persist_env_updates,
    test_provider_connection,
)
from ireceptionist.settings import get_settings

router = APIRouter()


class AdminIntegrationDefaultsPatch(BaseModel):
    stt_provider: Literal["deepgram", "groq", "sarvam"] | None = None
    llm_provider: Literal["sarvam", "groq", "openai"] | None = None
    tts_provider: Literal["sarvam", "cartesia", "elevenlabs", "deepgram"] | None = None
    telephony_provider: Literal["plivo", "exotel"] | None = None
    messaging_provider: Literal["dry_run", "twilio", "gupshup", "plivo", "msg91", "webhook"] | None = None
    otp_provider: Literal["", "dry_run", "msg91", "twilio", "plivo"] | None = None
    apply_to_active_tenant: bool = False


class AdminProviderConfigPatch(BaseModel):
    values: dict[str, str] = Field(default_factory=dict)
    clear_fields: list[str] = Field(default_factory=list)
    set_active_roles: list[Literal["stt", "llm", "tts", "telephony", "messaging", "otp"]] = Field(
        default_factory=list
    )


class ClientIntegrationsPatch(BaseModel):
    stt_provider: Literal["deepgram", "groq", "sarvam"] | None = None
    stt_model: str | None = Field(default=None, max_length=120)
    llm_provider: Literal["sarvam", "groq", "openai"] | None = None
    llm_model: str | None = Field(default=None, max_length=120)
    tts_provider: Literal["sarvam", "cartesia", "elevenlabs", "deepgram"] | None = None
    tts_model: str | None = Field(default=None, max_length=120)
    tts_voice: str | None = Field(default=None, max_length=120)
    whatsapp_enabled: bool | None = None
    sms_enabled: bool | None = None
    notification_webhook_url: str | None = Field(default=None, max_length=500)
    telephony_did: str | None = Field(default=None, max_length=40)


class TestWebhookRequest(BaseModel):
    webhook_url: str | None = Field(default=None, max_length=500)


@router.get("/api/v1/admin/integrations", dependencies=[Depends(require_superadmin)])
def get_admin_integrations(
    request: Request,
    settings: SettingsDep,
) -> dict[str, Any]:
    clients = list_client_configs(
        settings.client_configs_dir, database_url=settings.database_url
    )
    base_url = str(request.base_url).rstrip("/")
    return build_admin_integrations_snapshot(
        settings,
        clients,
        request_base_url=base_url,
    )


@router.patch("/api/v1/admin/integrations/defaults", dependencies=[Depends(require_superadmin)])
def update_admin_integration_defaults(
    payload: AdminIntegrationDefaultsPatch,
    request: Request,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    updates: dict[str, str] = {}
    if payload.stt_provider is not None:
        updates["STT_PROVIDER"] = payload.stt_provider
    if payload.llm_provider is not None:
        updates["LLM_PROVIDER"] = payload.llm_provider
    if payload.tts_provider is not None:
        updates["TTS_PROVIDER"] = payload.tts_provider
    if payload.telephony_provider is not None:
        updates["TELEPHONY_PROVIDER"] = payload.telephony_provider
    if payload.messaging_provider is not None:
        updates["MESSAGING_PROVIDER"] = payload.messaging_provider
    if payload.otp_provider is not None:
        updates["OTP_PROVIDER"] = payload.otp_provider

    if not updates:
        raise HTTPException(status_code=422, detail="No provider default changes provided.")

    try:
        changed_keys = persist_env_updates(updates, settings=settings)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if payload.apply_to_active_tenant:
        try:
            active_cfg = load_client_config(
                settings.active_client_id,
                settings.client_configs_dir,
                database_url=settings.database_url,
            )
            vp_updates: dict[str, Any] = {}
            if payload.stt_provider is not None:
                vp_updates["stt_provider"] = payload.stt_provider
            if payload.llm_provider is not None:
                vp_updates["llm_provider"] = payload.llm_provider
            if payload.tts_provider is not None:
                vp_updates["tts_provider"] = payload.tts_provider
            if vp_updates:
                updated_cfg = active_cfg.model_copy(
                    update={"voice_pipeline": active_cfg.voice_pipeline.model_copy(update=vp_updates)}
                )
                save_client_config(
                    updated_cfg,
                    settings.client_configs_dir,
                    database_url=settings.database_url,
                )
        except ClientConfigNotFoundError:
            pass

    auth_store.log_security_event(
        event_type="admin_integration_defaults_updated",
        client_id="*",
        actor_user_id=ctx.user.id if ctx.user else None,
        ip_address=get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers),
        detail={"changed_keys": changed_keys, "apply_to_active_tenant": payload.apply_to_active_tenant},
    )

    provider_fn = request.app.dependency_overrides.get(get_settings, get_settings)
    refreshed = provider_fn()
    clients = list_client_configs(
        refreshed.client_configs_dir, database_url=refreshed.database_url
    )
    snapshot = build_admin_integrations_snapshot(
        refreshed,
        clients,
        request_base_url=str(request.base_url).rstrip("/"),
    )
    snapshot["updated_keys"] = changed_keys
    return snapshot


@router.patch("/api/v1/admin/integrations/{provider_id}", dependencies=[Depends(require_superadmin)])
def update_admin_integration_provider(
    provider_id: str,
    payload: AdminProviderConfigPatch,
    request: Request,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    spec = PROVIDER_BY_ID.get(provider_id)
    if spec is None:
        raise HTTPException(status_code=404, detail=f"Unknown integration provider: {provider_id}")

    fields_by_key = {f.env_key: f for f in spec.fields}
    clear_set = set(payload.clear_fields)
    unknown_keys = (set(payload.values.keys()) | clear_set) - set(fields_by_key.keys())
    if unknown_keys:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported fields for {provider_id}: {', '.join(sorted(unknown_keys))}",
        )

    updates: dict[str, str] = {}
    for env_key, raw_val in payload.values.items():
        field_spec = fields_by_key[env_key]
        if field_spec.is_secret and not raw_val.strip() and env_key not in clear_set:
            # Preserve existing secret when secret field is left blank in UI
            continue
        updates[env_key] = raw_val

    for env_key in clear_set:
        updates[env_key] = ""

    role_to_env = {
        "stt": "STT_PROVIDER",
        "llm": "LLM_PROVIDER",
        "tts": "TTS_PROVIDER",
        "telephony": "TELEPHONY_PROVIDER",
        "messaging": "MESSAGING_PROVIDER",
        "otp": "OTP_PROVIDER",
    }
    for role in payload.set_active_roles:
        if role not in spec.roles:
            raise HTTPException(
                status_code=422,
                detail=f"Provider {provider_id} does not support role {role!r}.",
            )
        updates[role_to_env[role]] = provider_id

    if not updates:
        raise HTTPException(status_code=422, detail="No configuration changes provided.")

    try:
        changed_keys = persist_env_updates(updates, settings=settings)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    auth_store.log_security_event(
        event_type="admin_integration_provider_updated",
        client_id="*",
        actor_user_id=ctx.user.id if ctx.user else None,
        ip_address=get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers),
        detail={"provider_id": provider_id, "changed_keys": changed_keys},
    )

    provider_fn = request.app.dependency_overrides.get(get_settings, get_settings)
    refreshed = provider_fn()
    clients = list_client_configs(
        refreshed.client_configs_dir, database_url=refreshed.database_url
    )
    snapshot = build_admin_integrations_snapshot(
        refreshed,
        clients,
        request_base_url=str(request.base_url).rstrip("/"),
    )
    snapshot["updated_keys"] = changed_keys
    return snapshot


@router.post("/api/v1/admin/integrations/{provider_id}/test", dependencies=[Depends(require_superadmin)])
async def test_admin_integration(
    provider_id: str,
    settings: SettingsDep,
) -> dict[str, Any]:
    if provider_id not in PROVIDER_BY_ID:
        raise HTTPException(status_code=404, detail=f"Unknown integration provider: {provider_id}")
    return await test_provider_connection(provider_id, settings)


@router.get("/api/v1/clients/{client_id}/integrations", dependencies=[Depends(require_client_access)])
def get_client_integrations(
    client_id: str,
    settings: SettingsDep,
) -> dict[str, Any]:
    try:
        config = load_client_config(
            client_id, settings.client_configs_dir, database_url=settings.database_url
        )
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    creds_file = (
        config.integrations.google_credentials_file or settings.google_calendar_credentials_file
    )
    calendar = CalendarService(
        credentials_file=creds_file,
        default_calendar_id=config.integrations.google_calendar_id
        or settings.google_calendar_default_id,
        timezone=config.agency.timezone,
    )
    connected_email = read_connected_google_email(creds_file)
    cal_id = config.integrations.google_calendar_id or settings.google_calendar_default_id
    google_status = {
        "connected": calendar.is_live,
        "mode": "google_live" if calendar.is_live else "local_calendar",
        "connected_email": connected_email or (cal_id if "@" in cal_id else ""),
    }

    platform_ready = {
        "stt": {
            "deepgram": bool(settings.deepgram_api_key.strip()),
            "groq": bool(settings.groq_api_key.strip()),
            "sarvam": bool(settings.sarvam_api_key.strip()),
        },
        "llm": {
            "groq": bool(settings.groq_api_key.strip()),
            "openai": bool(settings.openai_api_key.strip()),
            "sarvam": bool(settings.sarvam_api_key.strip()),
        },
        "tts": {
            "sarvam": bool(settings.sarvam_api_key.strip()),
            "cartesia": bool(settings.cartesia_api_key.strip()),
            "elevenlabs": bool(settings.eleven_api_key.strip()),
            "deepgram": bool(settings.deepgram_api_key.strip()),
        },
        "messaging_provider": settings.messaging_provider,
        "telephony_provider": settings.telephony_provider,
        "google_oauth_configured": is_google_oauth_configured(settings),
    }

    return {
        "client_id": client_id,
        "agency_name": config.agency.name,
        "voice_pipeline": config.voice_pipeline.model_dump(),
        "integrations": config.integrations.model_dump(),
        "google_sync": {
            **google_status,
            "calendar_id": config.integrations.google_calendar_id,
            "official_calendar_url": "https://calendar.google.com",
        },
        "platform_capabilities": platform_ready,
        "official_tools": [
            {
                "id": "google_calendar",
                "name": "Google Calendar",
                "description": "Open your connected Google Calendar to manage slots & events.",
                "url": "https://calendar.google.com",
            },
            {
                "id": "agent_builder",
                "name": "Autonomous Agent Builder",
                "description": "Regenerate prompts, FAQs, and voice persona from natural language.",
                "url": f"/agent-builder/{client_id}",
            },
            {
                "id": "public_booking",
                "name": "Public Booking Page",
                "description": "Direct self-serve appointment scheduling page for prospects.",
                "url": f"/book/{client_id}",
            },
            {
                "id": "voice_demo",
                "name": "Live Voice Demo",
                "description": "Test your active STT/LLM/TTS voice pipeline in the browser.",
                "url": f"/demo/{client_id}",
            },
        ],
    }


@router.put("/api/v1/clients/{client_id}/integrations")
def update_client_integrations(
    client_id: str,
    payload: ClientIntegrationsPatch,
    request: Request,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    try:
        config = load_client_config(
            client_id, settings.client_configs_dir, database_url=settings.database_url
        )
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    vp_updates: dict[str, Any] = {}
    for field_name in ("stt_provider", "stt_model", "llm_provider", "llm_model", "tts_provider", "tts_model", "tts_voice"):
        val = getattr(payload, field_name)
        if val is not None:
            vp_updates[field_name] = val.strip() if isinstance(val, str) else val

    integ_updates: dict[str, Any] = {}
    if payload.whatsapp_enabled is not None:
        integ_updates["whatsapp_enabled"] = payload.whatsapp_enabled
    if payload.sms_enabled is not None:
        integ_updates["sms_enabled"] = payload.sms_enabled
    if payload.notification_webhook_url is not None:
        integ_updates["notification_webhook_url"] = payload.notification_webhook_url.strip()
    if payload.telephony_did is not None:
        if settings.auth_mode.lower() == "enforced" and (ctx.user is None or ctx.user.global_role != "superadmin"):
            raise HTTPException(status_code=403, detail="Only Superadmin can reassign telephony DID numbers.")
        integ_updates["telephony_did"] = payload.telephony_did.strip()

    updated_cfg = config.model_copy(
        update={
            "voice_pipeline": config.voice_pipeline.model_copy(update=vp_updates) if vp_updates else config.voice_pipeline,
            "integrations": config.integrations.model_copy(update=integ_updates) if integ_updates else config.integrations,
        }
    )
    validate_client_config_security(client_id, updated_cfg, settings)
    try:
        validate_unique_did(updated_cfg, settings.client_configs_dir, database_url=settings.database_url)
        save_client_config(updated_cfg, settings.client_configs_dir, database_url=settings.database_url)
    except DuplicateDIDError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    auth_store.log_security_event(
        event_type="client_integrations_updated",
        client_id=client_id,
        actor_user_id=ctx.user.id if ctx.user else None,
        ip_address=get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers),
        detail={"voice_pipeline_keys": sorted(vp_updates.keys()), "integration_keys": sorted(integ_updates.keys())},
    )
    return get_client_integrations(client_id, settings)


@router.post("/api/v1/clients/{client_id}/integrations/test-webhook")
async def test_client_webhook(
    client_id: str,
    payload: TestWebhookRequest,
    settings: SettingsDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    try:
        config = load_client_config(
            client_id, settings.client_configs_dir, database_url=settings.database_url
        )
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    raw_url = (payload.webhook_url or config.integrations.notification_webhook_url or "").strip()
    if not raw_url:
        raise HTTPException(status_code=422, detail="No notification webhook URL configured.")
    try:
        safe_url = validate_outbound_webhook_url(raw_url)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    t0 = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=5.0, follow_redirects=False) as client:
            resp = await client.post(
                safe_url,
                json={
                    "event": "ireceptionist.webhook.test",
                    "client_id": client_id,
                    "agency_name": config.agency.name,
                },
            )
        latency_ms = round((time.monotonic() - t0) * 1000, 1)
        return {
            "ok": resp.is_success,
            "status_code": resp.status_code,
            "latency_ms": latency_ms,
            "detail": f"Webhook endpoint responded with HTTP {resp.status_code}.",
        }
    except Exception as exc:  # noqa: BLE001
        latency_ms = round((time.monotonic() - t0) * 1000, 1)
        return {
            "ok": False,
            "status_code": None,
            "latency_ms": latency_ms,
            "detail": f"Webhook delivery failed: {type(exc).__name__}",
        }
