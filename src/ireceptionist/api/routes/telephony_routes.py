"""Telephony inbound webhook routes for Plivo and Exotel SIP bridging."""

from __future__ import annotations

from uuid import uuid4

from fastapi import APIRouter, Form, HTTPException, Query, Request, Response

from ireceptionist.api.deps import SettingsDep, StorageDep
from ireceptionist.api.telephony import (
    build_exotel_sip_payload,
    build_plivo_sip_xml,
    verify_exotel_signature,
    verify_plivo_signature,
)
from ireceptionist.config import (
    ClientConfig,
    ClientConfigNotFoundError,
    DuplicateDIDError,
    UnknownDIDError,
    resolve_client_by_did,
)
from ireceptionist.settings import AppSettings

router = APIRouter()


def _effective_webhook_url(request: Request, settings: AppSettings) -> str:
    raw_url = str(request.url).split("?")[0]
    if settings.trust_proxy_headers:
        proto = request.headers.get("X-Forwarded-Proto", "").split(",")[0].strip()
        host = request.headers.get("X-Forwarded-Host", "").split(",")[0].strip()
        if proto and host:
            return f"{proto}://{host}{request.url.path}"
        if proto and raw_url.startswith("http://") and proto == "https":
            return "https://" + raw_url[len("http://") :]
    return raw_url


def _resolve_inbound_target(
    called_did: str,
    settings: AppSettings,
    *,
    is_prod: bool,
) -> tuple[str, ClientConfig]:
    sip_uri = settings.livekit_sip_trunk_uri
    if not sip_uri:
        raise HTTPException(
            status_code=503,
            detail="LIVEKIT_SIP_TRUNK_URI is not configured.",
        )
    try:
        config = resolve_client_by_did(
            called_did,
            settings.client_configs_dir,
            settings.active_client_id,
            allow_fallback=not is_prod,
            database_url=settings.database_url,
        )
    except DuplicateDIDError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (UnknownDIDError, ClientConfigNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return sip_uri, config


@router.post("/telephony/plivo/inbound")
def plivo_inbound_webhook(
    request: Request,
    settings: SettingsDep,
    storage: StorageDep,
    From: str = Form(default=""),
    To: str = Form(default=""),
    CallUUID: str = Form(default=""),
) -> Response:
    plivo_sig = request.headers.get("X-Plivo-Signature-V2", "")
    plivo_nonce = request.headers.get("X-Plivo-Signature-V2-Nonce", "")
    is_prod = settings.app_env.lower() == "production"
    strict_webhooks = is_prod or settings.auth_mode.lower() == "enforced"
    if strict_webhooks and not settings.plivo_auth_token.strip():
        raise HTTPException(
            status_code=503,
            detail="PLIVO_AUTH_TOKEN is not configured for webhook verification.",
        )
    if strict_webhooks or settings.plivo_auth_token.strip():
        req_url = _effective_webhook_url(request, settings)
        if not verify_plivo_signature(
            request_url=req_url,
            nonce=plivo_nonce,
            signature=plivo_sig,
            auth_token=settings.plivo_auth_token,
        ):
            raise HTTPException(status_code=401, detail="Invalid Plivo webhook signature.")

    called_did = To.strip() if is_prod else (To.strip() or settings.plivo_did_number)
    sip_uri, config = _resolve_inbound_target(called_did, settings, is_prod=is_prod)

    room_name = f"plivo-{CallUUID or uuid4().hex[:12]}"
    storage.create_call_session(
        client_id=config.client_id,
        room_name=room_name,
        caller_number=From,
        called_did=called_did,
        telephony_provider="plivo",
        metadata={"call_uuid": CallUUID},
    )
    xml_body = build_plivo_sip_xml(
        sip_uri=sip_uri,
        caller_id=From or called_did,
    )
    return Response(content=xml_body, media_type="application/xml")


@router.post("/telephony/exotel/inbound")
def exotel_inbound_webhook(
    request: Request,
    settings: SettingsDep,
    storage: StorageDep,
    From: str = Query(default=""),
    To: str = Query(default=""),
    CallSid: str = Query(default=""),
    token: str = Query(default=""),
) -> dict[str, str]:
    exo_sig = request.headers.get("X-Exotel-Signature", "")
    is_prod = settings.app_env.lower() == "production"
    strict_webhooks = is_prod or settings.auth_mode.lower() == "enforced"
    if strict_webhooks and not settings.exotel_api_token.strip():
        raise HTTPException(
            status_code=503,
            detail="EXOTEL_API_TOKEN is not configured for webhook verification.",
        )
    if strict_webhooks or settings.exotel_api_token.strip():
        payload_str = f"CallSid={CallSid}&From={From}&To={To}"
        if not verify_exotel_signature(
            payload_str=payload_str,
            signature=exo_sig,
            token_param=token,
            api_token=settings.exotel_api_token,
        ):
            raise HTTPException(status_code=401, detail="Invalid Exotel webhook signature.")

    called_did = To.strip() if is_prod else (To.strip() or settings.exotel_did_number)
    sip_uri, config = _resolve_inbound_target(called_did, settings, is_prod=is_prod)

    room_name = f"exotel-{CallSid or uuid4().hex[:12]}"
    storage.create_call_session(
        client_id=config.client_id,
        room_name=room_name,
        caller_number=From,
        called_did=called_did,
        telephony_provider="exotel",
        metadata={"call_sid": CallSid},
    )
    return build_exotel_sip_payload(
        sip_uri=sip_uri,
        caller_number=From,
        called_did=called_did,
        call_sid=CallSid,
    )
