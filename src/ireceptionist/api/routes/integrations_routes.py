"""FastAPI routes for the Superadmin & Client Portal API Integrations Hub."""

from __future__ import annotations

import asyncio
import hmac
import time
from typing import Any, Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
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
    WhatsAppStorageDep,
    validate_client_config_security,
)
from ireceptionist.api.rate_limit import get_client_ip, shared_rate_limiter
from ireceptionist.config import (
    ClientConfigNotFoundError,
    DuplicateDIDError,
    list_client_configs,
    load_client_config,
    save_client_config,
    validate_unique_did,
)
from ireceptionist.integrations.brochure_storage import BrochureStorage
from ireceptionist.integrations.calendar import CalendarService
from ireceptionist.integrations.crypto import CredentialEncryptionError, encrypt_secret
from ireceptionist.integrations.google_oauth import (
    is_google_oauth_configured,
    read_connected_google_email,
)
from ireceptionist.integrations.messaging import (
    MessagingDispatcher,
    validate_outbound_webhook_url,
)
from ireceptionist.integrations.registry import (
    PROVIDER_BY_ID,
    build_admin_integrations_snapshot,
    persist_env_updates,
    test_provider_connection,
)
from ireceptionist.integrations.whatsapp_brochure import enabled as brochure_enabled
from ireceptionist.integrations.whatsapp_provisioning import (
    STANDARD_META_TEMPLATES,
    bootstrap_meta_templates,
    exchange_meta_embedded_signup_code,
    fetch_meta_templates,
    verify_meta_webhook_signature,
)
from ireceptionist.settings import get_settings

router = APIRouter()


class AdminIntegrationDefaultsPatch(BaseModel):
    stt_provider: Literal["deepgram", "groq", "sarvam"] | None = None
    llm_provider: Literal["sarvam", "groq", "openai"] | None = None
    tts_provider: Literal["sarvam", "cartesia", "elevenlabs", "deepgram"] | None = None
    telephony_provider: Literal["plivo", "exotel"] | None = None
    messaging_provider: Literal["dry_run", "twilio", "gupshup", "plivo", "msg91", "meta_cloud", "webhook"] | None = None
    otp_provider: Literal["", "dry_run", "msg91", "meta_cloud", "twilio", "plivo"] | None = None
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


class AdminWhatsAppTestRequest(BaseModel):
    to_phone: str = Field(min_length=7, max_length=24)
    kind: Literal["visit_confirm", "otp"] = "visit_confirm"


class ClientWhatsAppConnectRequest(BaseModel):
    mode: Literal["platform_shared", "meta_cloud", "msg91_dedicated"] = "platform_shared"
    display_number: str = Field(default="", max_length=24)
    waba_id: str = Field(default="", max_length=64)
    phone_number_id: str = Field(default="", max_length=64)
    access_token: str = Field(default="", max_length=512)
    oauth_code: str = Field(default="", max_length=512)
    msg91_integrated_number: str = Field(default="", max_length=24)
    template_map: dict[str, str] | None = None
    auto_bootstrap_templates: bool = False


class ClientWhatsAppTestRequest(BaseModel):
    to_phone: str = Field(min_length=7, max_length=24)


@router.get("/api/v1/admin/whatsapp/catalog", dependencies=[Depends(require_superadmin)])
async def admin_whatsapp_catalog(settings: SettingsDep) -> dict[str, Any]:
    templates: list[dict[str, Any]] = []
    meta_error = ""
    if settings.meta_whatsapp_waba_id.strip() and settings.meta_whatsapp_access_token.strip():
        try:
            templates = await fetch_meta_templates(
                settings.meta_whatsapp_waba_id, settings.meta_whatsapp_access_token
            )
        except Exception as exc:  # noqa: BLE001
            meta_error = f"Unable to fetch Meta templates: {exc}"
    return {
        "messaging_provider": settings.messaging_provider,
        "otp_provider": settings.otp_provider or settings.messaging_provider,
        "otp_channel_order": settings.otp_channel_order,
        "meta_configured": bool(
            settings.meta_whatsapp_phone_number_id.strip()
            and settings.meta_whatsapp_access_token.strip()
        ),
        "meta_app_id": settings.meta_whatsapp_app_id,
        "standard_templates": [t["name"] for t in STANDARD_META_TEMPLATES],
        "templates": templates,
        "meta_error": meta_error,
    }


@router.post("/api/v1/admin/whatsapp/bootstrap-templates", dependencies=[Depends(require_superadmin)])
async def admin_bootstrap_whatsapp_templates(settings: SettingsDep) -> dict[str, Any]:
    try:
        res = await bootstrap_meta_templates(
            settings.meta_whatsapp_waba_id, settings.meta_whatsapp_access_token
        )
        return {"ok": len(res["errors"]) == 0, **res}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Meta template bootstrap failed: {exc}") from exc


@router.post("/api/v1/admin/whatsapp/test-send", dependencies=[Depends(require_superadmin)])
async def admin_test_whatsapp_send(
    payload: AdminWhatsAppTestRequest,
    settings: SettingsDep,
    whatsapp_store: WhatsAppStorageDep,
) -> dict[str, Any]:
    dispatcher = MessagingDispatcher.for_tenant("*", settings, whatsapp_store=whatsapp_store)
    if payload.kind == "otp":
        ok = await dispatcher.send_otp(to_phone=payload.to_phone.strip(), otp="482910")
        return {
            "ok": ok,
            "kind": "otp",
            "provider": dispatcher._provider,
            "channel_used": dispatcher.last_channel,
            "detail": "Test OTP dispatched." if ok else (dispatcher.last_error or "OTP dispatch failed."),
        }
    report = await dispatcher.send_visit_confirmations(
        agency_name="iReceptionist Platform Test",
        project_name="Demo Residences",
        visit_time_display="Tomorrow 11:00 AM",
        prospect_name="Platform Admin",
        prospect_phone=payload.to_phone.strip(),
        agent_name="Demo RM",
        agent_phone="",
        whatsapp_enabled=True,
        sms_enabled=False,
    )
    return {
        "ok": report.whatsapp_sent,
        "kind": "visit_confirm",
        "provider": dispatcher._provider,
        "detail": (
            "Test WhatsApp confirmation dispatched."
            if report.whatsapp_sent
            else (dispatcher.last_error or "WhatsApp dispatch failed.")
        ),
    }


@router.get("/api/v1/clients/{client_id}/whatsapp")
def get_client_whatsapp_state(
    client_id: str,
    settings: SettingsDep,
    whatsapp_store: WhatsAppStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    require_client_access(client_id, settings, ctx)
    enc_key = settings.credential_encryption_key.strip() or settings.auth_session_secret.strip()
    channel = whatsapp_store.get_channel(client_id)
    sent_24h = whatsapp_store.count_recent_messages(client_id, hours=24)
    logs = whatsapp_store.list_message_logs(client_id, limit=25)
    return {
        "client_id": client_id,
        "platform_provider": settings.messaging_provider,
        "platform_shared_ready": settings.messaging_provider in {"meta_cloud", "msg91", "twilio", "gupshup"},
        "embedded_signup_app_id": settings.meta_whatsapp_app_id,
        "shared_daily_cap": settings.whatsapp_shared_daily_cap,
        "sent_last_24h": sent_24h,
        "channel": (
            channel.to_public_dict(encryption_key=enc_key)
            if channel
            else {
                "client_id": client_id,
                "mode": "platform_shared",
                "display_number": settings.msg91_whatsapp_integrated_number or "",
                "waba_id": "",
                "phone_number_id": "",
                "has_access_token": False,
                "masked_token": "",
                "msg91_integrated_number": "",
                "template_map": {},
                "status": "active",
                "last_error": "",
                "last_verified_at": None,
                "updated_at": None,
            }
        ),
        "recent_logs": [entry.to_dict() for entry in logs],
    }


@router.post("/api/v1/clients/{client_id}/whatsapp/connect")
async def connect_client_whatsapp_channel(
    client_id: str,
    payload: ClientWhatsAppConnectRequest,
    request: Request,
    settings: SettingsDep,
    whatsapp_store: WhatsAppStorageDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    enc_key = settings.credential_encryption_key.strip() or settings.auth_session_secret.strip()
    token_enc: str | None = None
    plain_token = payload.access_token.strip()

    if payload.mode == "meta_cloud":
        if payload.oauth_code.strip() and not plain_token:
            try:
                plain_token = await exchange_meta_embedded_signup_code(
                    settings, code=payload.oauth_code
                )
            except Exception as exc:
                raise HTTPException(status_code=422, detail=f"Meta Embedded Signup failed: {exc}") from exc
        if not payload.phone_number_id.strip():
            raise HTTPException(status_code=422, detail="phone_number_id is required for Meta Cloud mode.")
        if plain_token:
            try:
                token_enc = encrypt_secret(plain_token, enc_key)
            except CredentialEncryptionError as exc:
                raise HTTPException(status_code=500, detail=str(exc)) from exc
        else:
            existing = whatsapp_store.get_channel(client_id)
            if not (existing and existing.access_token_enc):
                raise HTTPException(status_code=422, detail="access_token or oauth_code is required.")
    elif payload.mode == "msg91_dedicated" and not payload.msg91_integrated_number.strip():
        raise HTTPException(status_code=422, detail="msg91_integrated_number is required.")

    bootstrap_result: dict[str, Any] | None = None
    if payload.mode == "meta_cloud" and payload.auto_bootstrap_templates and payload.waba_id.strip() and plain_token:
        try:
            bootstrap_result = await bootstrap_meta_templates(payload.waba_id, plain_token)
        except Exception as exc:  # noqa: BLE001
            bootstrap_result = {"errors": [{"name": "bootstrap", "error": str(exc)}]}

    saved = whatsapp_store.upsert_channel(
        client_id,
        mode=payload.mode,
        display_number=payload.display_number,
        waba_id=payload.waba_id,
        phone_number_id=payload.phone_number_id,
        access_token_enc=token_enc,
        msg91_integrated_number=payload.msg91_integrated_number,
        template_map=payload.template_map,
        status="active",
        verified=True,
    )
    auth_store.log_security_event(
        event_type="whatsapp.channel_updated",
        client_id=client_id,
        actor_user_id=ctx.user.id if ctx.user else None,
        ip_address=get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers),
        detail={"mode": payload.mode, "phone_number_id": payload.phone_number_id},
    )
    return {
        "ok": True,
        "channel": saved.to_public_dict(encryption_key=enc_key),
        "bootstrap": bootstrap_result,
    }


@router.post("/api/v1/clients/{client_id}/whatsapp/test-send")
async def test_client_whatsapp_send(
    client_id: str,
    payload: ClientWhatsAppTestRequest,
    settings: SettingsDep,
    whatsapp_store: WhatsAppStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    allowed, retry_after = shared_rate_limiter.check(
        f"test_wa:{client_id}",
        limit=5,
        window_seconds=3600,
        database_url=settings.database_url,
    )
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Sample WhatsApp limit reached (5/hour). Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )
    try:
        config = load_client_config(
            client_id, settings.client_configs_dir, database_url=settings.database_url
        )
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    dispatcher = MessagingDispatcher.for_tenant(client_id, settings, whatsapp_store=whatsapp_store)
    report = await dispatcher.send_visit_confirmations(
        agency_name=config.agency.name,
        project_name=(config.inventory[0].name if config.inventory else "Featured Project"),
        visit_time_display="Tomorrow 11:00 AM (Sample)",
        prospect_name="Team Test",
        prospect_phone=payload.to_phone.strip(),
        agent_name=config.agency.failover_agent_name,
        agent_phone=config.agency.failover_agent_phone,
        whatsapp_enabled=True,
        sms_enabled=False,
    )
    return {
        "ok": report.whatsapp_sent,
        "provider": dispatcher._provider,
        "detail": (
            "Sample WhatsApp confirmation sent."
            if report.whatsapp_sent
            else (dispatcher.last_error or "Sample WhatsApp send failed.")
        ),
    }


@router.get("/api/v1/clients/{client_id}/messaging/logs")
def list_client_messaging_logs(
    client_id: str,
    settings: SettingsDep,
    whatsapp_store: WhatsAppStorageDep,
    ctx: SessionCtxDep,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    require_client_access(client_id, settings, ctx)
    logs = whatsapp_store.list_message_logs(client_id, limit=limit)
    return {"client_id": client_id, "logs": [entry.to_dict() for entry in logs]}


@router.get("/webhooks/whatsapp/status")
def verify_whatsapp_webhook(
    settings: SettingsDep,
    hub_mode: str = Query(default="", alias="hub.mode"),
    hub_verify_token: str = Query(default="", alias="hub.verify_token"),
    hub_challenge: str = Query(default="", alias="hub.challenge"),
) -> Response:
    expected = settings.meta_whatsapp_verify_token.strip()
    if hub_mode == "subscribe" and expected and hmac.compare_digest(hub_verify_token.strip(), expected):
        return Response(content=hub_challenge, media_type="text/plain")
    raise HTTPException(status_code=403, detail="Invalid WhatsApp webhook verification token.")


@router.post("/webhooks/whatsapp/status")
async def whatsapp_status_webhook(
    request: Request,
    settings: SettingsDep,
    whatsapp_store: WhatsAppStorageDep,
) -> dict[str, Any]:
    body_bytes = await request.body()
    is_prod = settings.app_env.lower() == "production"
    app_secret = settings.meta_whatsapp_app_secret.strip()
    if is_prod and not app_secret:
        raise HTTPException(status_code=503, detail="META_WHATSAPP_APP_SECRET is not configured.")
    if is_prod or app_secret:
        sig = request.headers.get("X-Hub-Signature-256", "")
        if not verify_meta_webhook_signature(
            body_bytes=body_bytes, signature_header=sig, app_secret=app_secret
        ):
            raise HTTPException(status_code=401, detail="Invalid Meta WhatsApp webhook signature.")

    try:
        payload = await request.json()
    except (ValueError, RuntimeError):
        return {"ok": True, "updated": 0, "opt_outs": 0}

    updated = 0
    opt_outs = 0
    brochures = BrochureStorage(settings.database_url) if brochure_enabled(settings) else None
    if not isinstance(payload, dict):
        return {"ok": True, "updated": 0, "opt_outs": 0}
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            waba_id = str(entry.get("id") or "")
            phone_id = str((value.get("metadata") or {}).get("phone_number_id") or "")
            for st in value.get("statuses") or []:
                msg_id = str(st.get("id") or "").strip()
                raw_status = str(st.get("status") or "").strip().lower()
                if raw_status not in {"sent", "delivered", "read", "failed"}:
                    continue
                errs = st.get("errors") or []
                err_txt = ""
                if errs and isinstance(errs[0], dict):
                    err_txt = str(errs[0].get("title") or errs[0].get("message") or "")
                if brochures and msg_id and waba_id and phone_id:
                    try:
                        job_id = str(UUID(str(st.get("biz_opaque_callback_data", ""))))
                    except ValueError:
                        job_id = None
                    try:
                        receipt_time = int(st.get("timestamp") or 0)
                    except (TypeError, ValueError):
                        receipt_time = 0
                    error_code = errs[0].get("code") if errs and isinstance(errs[0], dict) else None
                    if await asyncio.to_thread(
                        brochures.receipt, waba_id, phone_id, msg_id, job_id, raw_status,
                        receipt_time, str(error_code) if isinstance(error_code, int) else "",
                    ):
                        updated += 1
                        continue
                if whatsapp_store.update_message_status(msg_id, raw_status, error_detail=err_txt):
                    updated += 1

            for msg in value.get("messages") or []:
                sender = str(msg.get("from") or "").strip()
                text_body = str(((msg.get("text") or {}).get("body")) or "").strip().upper()
                if sender and text_body in {"STOP", "UNSUBSCRIBE", "STOP ALL"}:
                    opt_out_tenant = "*"
                    if brochures and phone_id and waba_id:
                        owners = await asyncio.to_thread(brochures.execute, "*", """
                            SELECT client_id FROM tenant_whatsapp_brochures
                             WHERE waba_id = %s AND phone_number_id = %s
                            """, (waba_id, phone_id))
                        if owners:
                            opt_out_tenant = owners[0]["client_id"]
                    await asyncio.to_thread(whatsapp_store.set_opt_out, opt_out_tenant, sender,
                                            opted_out=True, reason="whatsapp_stop")
                    opt_outs += 1
    return {"ok": True, "updated": updated, "opt_outs": opt_outs}
