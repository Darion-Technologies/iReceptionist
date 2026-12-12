"""Tenant onboarding and trusted post-call webhooks for WhatsApp brochures."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import time
from collections.abc import AsyncIterator
from typing import Annotated
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, Depends, Form, HTTPException, Request, UploadFile
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, Field, StrictBool, ValidationError

from ireceptionist.api.auth_routes import SessionCtxDep
from ireceptionist.api.deps import SettingsDep
from ireceptionist.integrations.brochure_storage import BrochureStorage
from ireceptionist.integrations.messaging import validate_outbound_webhook_url
from ireceptionist.integrations.whatsapp_brochure import (
    Graph,
    MetaError,
    aws_client,
    decrypt_token,
    enabled,
    token_context,
)

router = APIRouter()
BASE = "/api/v1/clients/{client_id}/whatsapp/brochure"
MAX_PDF = 15 * 1024 * 1024

_ERROR_MESSAGES = {
    "reconnect_required": "The Meta authorization expired or was revoked. Reconnect with Meta.",
    "invalid_waba_grant": "Meta did not grant this app permission for the selected WhatsApp account.",
    "invalid_phone_grant": "The selected phone does not belong to the WhatsApp account.",
    "template_unavailable": "Select an approved template in the connected Meta account and language.",
    "invalid_template_components": "Use a document header and three positional body fields ({{1}}, {{2}}, {{3}}).",
    "rate_limited": "Meta rate limit reached. Try again after the indicated delay.",
    "meta_unavailable": "Meta is temporarily unavailable.",
    "subscription_failed": "Meta did not confirm the webhook subscription. Retry activation.",
    "meta_133005": "The WhatsApp two-step verification PIN did not match.",
    "meta_133006": "Verify the phone number in Meta, then retry activation.",
    "registration_failed": "Meta did not confirm phone registration. Check the two-step verification PIN.",
}


class Exchange(BaseModel):
    code: str = Field(min_length=1, max_length=4096)
    waba_id: str = Field(pattern=r"^[0-9]{1,32}$")
    phone_number_id: str = Field(pattern=r"^[0-9]{1,32}$")


class Register(BaseModel):
    pin: str | None = Field(default=None, pattern=r"^[0-9]{6}$")


class PostCall(BaseModel):
    call_session_id: UUID
    lead_id: UUID
    tenant_id: str = Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9_.-]+$")
    whatsapp_brochure_opt_in: StrictBool


def _check_admin(client_id: str, ctx: SessionCtxDep) -> None:
    if not ctx.user:
        raise HTTPException(401, "Sign in to manage WhatsApp brochures.")
    if ctx.user.global_role != "superadmin" and not any(
        item.client_id == client_id and item.role in {"client_owner", "client_manager"}
        for item in ctx.memberships
    ):
        raise HTTPException(
            403, "Only workspace owners or managers can manage WhatsApp brochures."
        )


def _store(settings: SettingsDep) -> BrochureStorage:
    if not enabled(settings):
        raise HTTPException(503, "WhatsApp brochure delivery is unavailable.")
    return BrochureStorage(settings.database_url)


async def _graph(settings: SettingsDep) -> AsyncIterator[Graph]:
    async with httpx.AsyncClient(timeout=12, follow_redirects=False) as client:
        yield Graph(settings, client)


StoreDep = Annotated[BrochureStorage, Depends(_store)]
GraphDep = Annotated[Graph, Depends(_graph)]
AdminDep = Annotated[None, Depends(_check_admin)]


def _meta_http(exc: MetaError) -> HTTPException:
    code = 429 if exc.code == "rate_limited" else 503 if exc.retry_after else 422
    headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else None
    return HTTPException(
        code,
        _ERROR_MESSAGES.get(exc.code, f"Meta rejected the request ({exc.code})."),
        headers=headers,
    )


def _public(config: dict | None) -> dict | None:
    if config is None:
        return None
    return {
        key: config[key]
        for key in (
            "waba_id",
            "phone_number_id",
            "token_expires_at",
            "webhook_status",
            "phone_registered",
            "brochure_template_name",
            "brochure_template_language",
            "brochure_media_url",
        )
    } | {"has_uploaded_pdf": bool(config["brochure_s3_key"])}


@router.get(BASE)
def get_brochure(client_id: str, settings: SettingsDep, _: AdminDep) -> dict:
    ready = enabled(settings)
    return {
        "enabled": ready,
        "app_id": settings.meta_whatsapp_app_id if ready else "",
        "config_id": settings.meta_whatsapp_embedded_signup_config_id if ready else "",
        "graph_version": settings.whatsapp_brochure_graph_version,
        "uploads_enabled": ready and bool(settings.whatsapp_brochure_s3_bucket),
        "connection": _public(BrochureStorage(settings.database_url).config(client_id))
        if ready
        else None,
    }


async def _subscribe(
    store: BrochureStorage, graph: Graph, client_id: str, config: dict, token: str
) -> None:
    try:
        result = await graph.request(
            "POST", f"{config['waba_id']}/subscribed_apps", token
        )
        if not result.get("success"):
            raise MetaError("subscription_failed")
    except MetaError:
        await asyncio.to_thread(
            store.execute,
            client_id,
            """
            UPDATE tenant_whatsapp_brochures SET webhook_status = 'error'
             WHERE client_id = %s AND access_token_enc = %s RETURNING client_id
            """,
            (client_id, config["access_token_enc"]),
        )
        raise
    updated = await asyncio.to_thread(
        store.execute,
        client_id,
        """
        UPDATE tenant_whatsapp_brochures SET webhook_status = 'subscribed'
         WHERE client_id = %s AND access_token_enc = %s RETURNING client_id
        """,
        (client_id, config["access_token_enc"]),
    )
    if not updated:
        raise HTTPException(409, "WhatsApp settings changed. Reload this page.")


@router.post(f"{BASE}/exchange")
async def exchange(
    client_id: str,
    payload: Exchange,
    settings: SettingsDep,
    store: StoreDep,
    graph: GraphDep,
    _: AdminDep,
) -> dict:
    try:
        token, expiration = await graph.exchange(
            payload.code, payload.waba_id, payload.phone_number_id
        )

        def encrypt() -> bytes:
            return aws_client("kms").encrypt(
                KeyId=settings.whatsapp_brochure_kms_key_id,
                Plaintext=token.encode(),
                EncryptionContext=token_context(
                    client_id, payload.model_dump(exclude={"code"})
                ),
            )["CiphertextBlob"]

        ciphertext = await asyncio.to_thread(encrypt)
        rows = await asyncio.to_thread(
            store.execute,
            client_id,
            """
            INSERT INTO tenant_whatsapp_brochures AS saved
                (client_id, waba_id, phone_number_id, access_token_enc, token_expires_at)
            SELECT client_id, %s, %s, %s, %s FROM tenants WHERE client_id = %s AND is_active
            ON CONFLICT (client_id) DO UPDATE SET waba_id = EXCLUDED.waba_id,
                phone_number_id = EXCLUDED.phone_number_id, access_token_enc = EXCLUDED.access_token_enc,
                token_expires_at = EXCLUDED.token_expires_at, webhook_status = 'pending',
                phone_registered = (saved.phone_number_id = EXCLUDED.phone_number_id AND saved.phone_registered),
                brochure_template_name = CASE WHEN saved.waba_id = EXCLUDED.waba_id
                    THEN saved.brochure_template_name ELSE '' END
            RETURNING *
            """,
            (
                payload.waba_id,
                payload.phone_number_id,
                ciphertext,
                expiration,
                client_id,
            ),
        )
        if not rows:
            raise HTTPException(404, "Workspace is inactive or unavailable.")
        await _subscribe(store, graph, client_id, rows[0], token)
    except UniqueViolation:
        raise HTTPException(
            409, "This WhatsApp phone is connected to another workspace."
        ) from None
    except MetaError as exc:
        raise _meta_http(exc) from None
    except (BotoCoreError, ClientError):
        raise HTTPException(
            503, "AWS could not protect the Meta credentials."
        ) from None
    return {"connection": _public(await asyncio.to_thread(store.config, client_id))}


@router.post(f"{BASE}/register")
async def register(
    client_id: str,
    payload: Register,
    settings: SettingsDep,
    store: StoreDep,
    graph: GraphDep,
    _: AdminDep,
) -> dict:
    config = await asyncio.to_thread(store.config, client_id)
    if not config:
        raise HTTPException(409, "Connect with Meta first.")
    try:
        token = await decrypt_token(settings, client_id, config)
        if config["webhook_status"] != "subscribed":
            await _subscribe(store, graph, client_id, config, token)
        if not config["phone_registered"]:
            if not payload.pin:
                raise HTTPException(
                    422, "Enter the six-digit WhatsApp two-step verification PIN."
                )
            response = await graph.request(
                "POST",
                f"{config['phone_number_id']}/register",
                token,
                payload={"messaging_product": "whatsapp", "pin": payload.pin},
            )
            if not response.get("success"):
                raise MetaError("registration_failed")
            rows = await asyncio.to_thread(
                store.execute,
                client_id,
                """
                UPDATE tenant_whatsapp_brochures SET phone_registered = TRUE
                 WHERE client_id = %s AND access_token_enc = %s RETURNING client_id
                """,
                (client_id, config["access_token_enc"]),
            )
            if not rows:
                raise HTTPException(409, "WhatsApp settings changed. Reload this page.")
    except MetaError as exc:
        raise _meta_http(exc) from None
    except (BotoCoreError, ClientError):
        raise HTTPException(503, "AWS could not read the Meta credentials.") from None
    return {"connection": _public(await asyncio.to_thread(store.config, client_id))}


@router.put(BASE)
async def configure(
    client_id: str,
    settings: SettingsDep,
    store: StoreDep,
    graph: GraphDep,
    _: AdminDep,
    template_name: Annotated[str, Form(pattern=r"^[a-z0-9_]{1,512}$")],
    template_language: Annotated[str, Form(pattern=r"^[a-z]{2,3}(_[A-Z]{2})?$")] = "en",
    media_url: Annotated[str, Form(max_length=2048)] = "",
    pdf: UploadFile | None = None,
) -> dict:
    config = await asyncio.to_thread(store.config, client_id)
    if not config:
        raise HTTPException(409, "Connect with Meta first.")
    media_url = media_url.strip()
    if media_url and pdf:
        raise HTTPException(422, "Provide either a PDF file or an HTTPS PDF link.")
    if media_url:
        try:
            parsed = urlsplit(media_url)
            if parsed.username or parsed.password or parsed.fragment:
                raise ValueError
            await asyncio.to_thread(validate_outbound_webhook_url, media_url)
        except ValueError:
            raise HTTPException(422, "Enter a public HTTPS link to the PDF.") from None
    if not (
        pdf or media_url or config["brochure_media_url"] or config["brochure_s3_key"]
    ):
        raise HTTPException(422, "Attach or link a brochure PDF.")
    s3_key = ""
    uploaded_key = ""
    try:
        token = await decrypt_token(settings, client_id, config)
        await graph.check_template(
            config["waba_id"], token, template_name, template_language
        )
        if pdf:
            if not settings.whatsapp_brochure_s3_bucket:
                raise HTTPException(
                    503,
                    "PDF upload storage is unavailable. You can provide an HTTPS link.",
                )
            data = await pdf.read(MAX_PDF + 1)
            if len(data) > MAX_PDF or not data.startswith(b"%PDF-"):
                raise HTTPException(422, "Upload a PDF of 15 MB or less.")
            scope = hashlib.sha256(client_id.encode()).hexdigest()
            uploaded_key = f"whatsapp-brochures/{scope}/{uuid4()}.pdf"

            def upload() -> None:
                aws_client("s3").put_object(
                    Bucket=settings.whatsapp_brochure_s3_bucket,
                    Key=uploaded_key,
                    Body=data,
                    ContentType="application/pdf",
                    ServerSideEncryption="AES256",
                )

            await asyncio.to_thread(upload)
            s3_key = uploaded_key
        elif not media_url:
            media_url, s3_key = config["brochure_media_url"], config["brochure_s3_key"]
        rows = await asyncio.to_thread(
            store.execute,
            client_id,
            """
            UPDATE tenant_whatsapp_brochures SET brochure_template_name = %s,
                brochure_template_language = %s, brochure_media_url = %s, brochure_s3_key = %s
             WHERE client_id = %s AND access_token_enc = %s
               AND brochure_media_url = %s AND brochure_s3_key = %s
            RETURNING *
            """,
            (
                template_name,
                template_language,
                media_url,
                s3_key,
                client_id,
                config["access_token_enc"],
                config["brochure_media_url"],
                config["brochure_s3_key"],
            ),
        )
    except MetaError as exc:
        raise _meta_http(exc) from None
    except (BotoCoreError, ClientError):
        raise HTTPException(503, "AWS could not access brochure storage.") from None
    if not rows:
        if uploaded_key:
            await _delete_pdf(settings, uploaded_key)
        raise HTTPException(409, "WhatsApp settings changed. Reload this page.")
    return {"connection": _public(rows[0])}


async def _delete_pdf(settings: SettingsDep, key: str) -> None:
    def delete() -> None:
        aws_client("s3").delete_object(
            Bucket=settings.whatsapp_brochure_s3_bucket, Key=key
        )

    try:
        await asyncio.to_thread(delete)
    except (BotoCoreError, ClientError):
        # The replacement is already committed. An unused private object remains.
        return


@router.post("/webhooks/ireceptionist/post-call", status_code=202)
async def post_call(request: Request, settings: SettingsDep, store: StoreDep) -> dict:
    secret = settings.whatsapp_brochure_post_call_secret
    timestamp = request.headers.get("X-iReceptionist-Timestamp", "")
    if (
        not secret
        or not timestamp.isdecimal()
        or len(timestamp) > 12
        or abs(time.time() - int(timestamp)) > 300
    ):
        raise HTTPException(401, "Invalid post-call signature.")
    raw = await request.body()
    expected = hmac.new(
        secret.encode(), timestamp.encode() + b"." + raw, hashlib.sha256
    ).hexdigest()
    signature = request.headers.get("X-iReceptionist-Signature", "")
    if not hmac.compare_digest(signature.encode(), f"sha256={expected}".encode()):
        raise HTTPException(401, "Invalid post-call signature.")
    try:
        event = PostCall.model_validate_json(raw)
    except ValidationError:
        raise HTTPException(422, "Invalid post-call event.") from None
    if not event.whatsapp_brochure_opt_in:
        return {"status": "skipped_no_opt_in"}
    job = await asyncio.to_thread(
        store.enqueue, event.tenant_id, str(event.call_session_id), str(event.lead_id)
    )
    return job or {"status": "skipped_ineligible"}
