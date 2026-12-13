"""Call recording playback and tenant CRM controls."""

import hmac
import json
import logging
import re
import shutil
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field

from ireceptionist.api.auth_routes import (
    SessionCtxDep,
    _require_client_admin,
    require_client_access,
)
from ireceptionist.api.deps import OperationsStorageDep, SettingsDep, StorageDep
from ireceptionist.integrations import call_connections as cc
from ireceptionist.integrations.messaging import validate_outbound_webhook_url
from ireceptionist.operations import StructuredActionProposal, submit_action_proposal

router = APIRouter(prefix="/api/v1")
log = logging.getLogger(__name__)


def check(s):
    if (
        not s.call_connections_enabled
        or not s.database_url
        or s.auth_mode != "enforced"
    ):
        raise HTTPException(503, "Call connections are not configured on this server.")


@router.get("/clients/{tenant}/call-connections")
def get_connections(tenant: str, settings: SettingsDep, ctx: SessionCtxDep):
    _require_client_admin(tenant, settings, ctx)
    check(settings)
    rev, c = cc.connection(settings, tenant)
    rows = cc.query(
        settings,
        tenant,
        """SELECT revision=%s AS current_revision,status,count(*) FROM call_delivery
        WHERE client_id=%s GROUP BY 1,2""",
        (rev, tenant),
    )
    failures = cc.query(
        settings,
        tenant,
        """SELECT count(*) FROM call_sessions
        WHERE client_id=%s AND metadata->>'recording_error'='true'""",
        (tenant,),
    )[0][0]
    low_disk = False
    if not settings.recording_bucket:
        try:
            directory = settings.recording_directory.absolute()
            while not directory.exists() and directory.parent != directory:
                directory = directory.parent
            low_disk = shutil.disk_usage(directory).free < 1_500_000_000
        except OSError:
            low_disk = None
    return {
        "recording_failures": failures,
        "low_disk": low_disk,
        "config": c.model_dump(exclude={"token", "inbound_key"}),
        "inbound": bool(c.inbound_key),
        "counts": {status: n for current, status, n in rows if current},
        "previous_counts": {status: n for current, status, n in rows if not current},
        "bucket": bool(settings.recording_bucket),
        "cloud": bool(
            settings.livekit_session_token and settings.livekit_cloud_project
        ),
    }


def validate(c):
    patterns = {
        "hubspot": r"[a-z][a-z0-9_]{0,99}",
        "zoho": r"com|in|eu|com\.au|jp|ca",
        "sheets": r"[a-zA-Z0-9_-]{10,160}",
        "leadsquared": r"[a-z0-9-]+\.leadsquared\.com",
        "sell.do": r".*",
    }
    if len(set(c.mapping.values())) != len(c.mapping):
        raise ValueError("Map each destination only once.")
    if c.provider != "off":
        if not c.token or (c.provider == "webhook" and len(c.token) < 24):
            raise ValueError(
                "Enter provider credentials or a signing secret of at least 24 characters."
            )
        if c.provider == "webhook":
            if not c.destination:
                raise ValueError("Enter the HTTPS webhook URL.")
            validate_outbound_webhook_url(c.destination)
        elif not re.fullmatch(patterns[c.provider], c.destination):
            raise ValueError("Invalid destination for provider.")
        if c.provider == "leadsquared" and ":" not in c.token:
            raise ValueError("Use accessKey:secretKey")
    if c.inbound_key and len(c.inbound_key) < 32:
        raise ValueError("Use at least 32 characters for inbound authentication.")
    if any(
        not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,99}", v) for v in c.mapping.values()
    ):
        raise ValueError("Use CRM API field names.")


@router.put("/clients/{tenant}/call-connections")
def update_connections(
    tenant: str, c: cc.Connection, settings: SettingsDep, ctx: SessionCtxDep
):
    _require_client_admin(tenant, settings, ctx)
    check(settings)
    try:
        validate(c)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    cc.save_connection(settings, tenant, c)
    return {"saved": True}


class RecordingPreferences(BaseModel):
    archive: bool
    retention: int = Field(ge=1, le=365)
    downloads: bool


@router.patch("/clients/{tenant}/call-connections/recording")
def update_recording(
    tenant: str, preferences: RecordingPreferences, settings: SettingsDep, ctx: SessionCtxDep
):
    _require_client_admin(tenant, settings, ctx)
    check(settings)
    cc.save_connection(settings, tenant, recording=preferences)
    return {"saved": True}


@router.post("/clients/{tenant}/call-connections/test")
async def test_delivery(tenant: str, settings: SettingsDep, ctx: SessionCtxDep):
    _require_client_admin(tenant, settings, ctx)
    check(settings)
    _, c = cc.connection(settings, tenant)
    if c.provider != "webhook":
        raise HTTPException(422, "Select a webhook first.")
    try:
        await cc.deliver(
            c,
            {
                "phone": "+12025550100",
                "name": "Test Caller",
                "call_id": "test",
                "summary": "Synthetic test",
            },
            testing=True,
        )
    except Exception:  # noqa: BLE001
        raise HTTPException(502, "Webhook test failed.") from None
    return {"sent": True}


@router.post("/clients/{tenant}/call-connections/import")
def import_history(tenant: str, settings: SettingsDep, ctx: SessionCtxDep):
    _require_client_admin(tenant, settings, ctx)
    check(settings)
    _, c = cc.connection(settings, tenant)
    if not (
        c.archive and settings.livekit_session_token and settings.livekit_cloud_project
    ):
        raise HTTPException(422, "Enable recording storage and LiveKit access first.")
    rows = cc.query(
        settings,
        tenant,
        """INSERT INTO audio_import(client_id,call_id)
      SELECT c.client_id,c.id FROM call_sessions c LEFT JOIN call_audio a ON a.call_id=c.id AND a.client_id=c.client_id
      WHERE c.client_id=%s AND c.status='completed' AND c.caller_number!='ERASED' AND a.call_id IS NULL
      AND c.started_at>now()-%s*interval '1 day' AND (c.metadata->>'archive_enabled') IS DISTINCT FROM 'false'
      ON CONFLICT(client_id,call_id) DO UPDATE SET attempts=0,due=now() WHERE audio_import.attempts>=5 RETURNING call_id""",
        (tenant, min(c.retention, 30)),
    )
    return {"queued": len(rows)}


@router.post("/clients/{tenant}/call-connections/retry")
def retry(tenant: str, settings: SettingsDep, ctx: SessionCtxDep):
    _require_client_admin(tenant, settings, ctx)
    check(settings)
    rev, _ = cc.connection(settings, tenant)
    rows = cc.query(
        settings,
        tenant,
        "UPDATE call_delivery SET status='queued',attempts=0,due=now() WHERE client_id=%s AND revision=%s AND status='failed' RETURNING call_id",
        (tenant, rev),
    )
    return {"queued": len(rows)}


class Context(BaseModel):
    phone: str = Field(max_length=24)
    owner: str = Field("", max_length=80)
    interests: str = Field("", max_length=400)
    language: str = Field("", max_length=8)
    do_not_contact: bool = False
    closed: bool = False
    callback_requested: bool = False
    voice_consent: bool = False
    event_id: str = Field("", max_length=80, pattern=r"^[a-zA-Z0-9_-]*$")
    delay_minutes: int = Field(0, ge=0, le=10080)


@router.post("/clients/{tenant}/crm-context")
def context(
    tenant: str,
    data: Context,
    request: Request,
    settings: SettingsDep,
    ops: OperationsStorageDep,
):
    check(settings)
    _, c = cc.connection(settings, tenant)
    if not c.inbound_key or not hmac.compare_digest(
        request.headers.get("authorization", "").encode(),
        ("Bearer " + c.inbound_key).encode(),
    ):
        raise HTTPException(403, "Invalid integration credentials.")
    try:
        digest = cc.phone_hash(settings, tenant, data.phone)
    except ValueError:
        raise HTTPException(422, "Invalid phone") from None
    if data.callback_requested and (
        not data.voice_consent
        or not data.event_id
        or data.closed
        or data.do_not_contact
        or not re.fullmatch(r"\+[1-9]\d{9,14}", data.phone)
    ):
        raise HTTPException(
            422,
            "Callbacks require explicit voice consent, E.164 phone, open status and a unique event ID.",
        )
    previous = cc.lookup(settings, tenant, data.phone)
    merged = {**previous, **data.model_dump(exclude={"phone"}, exclude_unset=True)}
    if data.callback_requested and (
        merged.get("closed") or merged.get("do_not_contact")
    ):
        raise HTTPException(409, "Contact is suppressed.")
    encrypted = cc.encrypt_secret(json.dumps(merged), cc.key(settings))
    cc.query(
        settings,
        tenant,
        """INSERT INTO crm_context(client_id,phone_hash,data) VALUES (%s,%s,%s)
    ON CONFLICT(client_id,phone_hash) DO UPDATE SET data=excluded.data,updated=now()""",
        (tenant, digest, encrypted),
    )
    if data.callback_requested:
        wf, created = submit_action_proposal(
            client_id=tenant,
            ops_storage=ops,
            idempotency_key=f"crm:{tenant}:{data.event_id}",
            proposal=StructuredActionProposal(
                workflow_type="nurture_followup",
                channel="voice",
                customer_phone=data.phone,
                scheduled_delay_minutes=data.delay_minutes,
                message_summary="Requested callback about a recent enquiry.",
                metadata={"crm_consent": True, "crm_event": data.event_id},
            ),
        )
        return {"saved": True, "workflow": wf.id, "created": created}
    return {"saved": True}


@router.get("/calls/{cid}/recording")
def recording(
    cid: str,
    settings: SettingsDep,
    storage: StorageDep,
    ctx: SessionCtxDep,
    response: Response,
    download: bool = False,
    stream: bool = False,
    range_header: Annotated[str | None, Header(alias="Range")] = None,
):
    response.headers["Cache-Control"] = "private, no-store"
    check(settings)
    if settings.auth_mode == "enforced" and ctx.user is None:
        raise HTTPException(401, "Sign in to access recordings.")
    call = storage.get_call_session(cid)
    if not call or call.caller_number == "ERASED":
        raise HTTPException(404, "No recording available.")
    tenant = call.client_id
    require_client_access(tenant, settings, ctx)
    _require_client_admin(tenant, settings, ctx)
    _, c = cc.connection(settings, tenant)
    if download and not c.downloads:
        raise HTTPException(403, "Downloads disabled.")
    if not c.archive or call.started_at + timedelta(days=c.retention) <= datetime.now(
        UTC
    ):
        raise HTTPException(404, "Recording disabled or expired.")
    rows = cc.query(
        settings,
        tenant,
        "SELECT started,remote FROM call_audio WHERE client_id=%s AND call_id=%s AND expires>now()",
        (tenant, cid),
    )
    if not rows:
        if call.metadata.get("archive_enabled") is False:
            raise HTTPException(404, "Recording was disabled.")
        try:
            started = cc.import_recording(settings, call, c)
            if started is None:
                return {"status": "unavailable"}
        except Exception:  # noqa: BLE001
            raise HTTPException(
                502, "Recording import unavailable. Check LiveKit and storage settings."
            ) from None
    else:
        started = rows[0][0]
    remote = rows[0][1] if rows else bool(settings.recording_bucket)
    if not remote:
        if stream:
            log.info(
                "Recording stream user=%s tenant=%s call=%s download=%s",
                ctx.user.id,
                tenant,
                cid,
                download,
            )
            try:
                audio = cc.local_audio(settings, tenant, cid)
            except FileNotFoundError:
                raise HTTPException(404, "Recording unavailable.") from None
            return audio_response(audio, range_header, download)
        log.info(
            "Local recording access user=%s tenant=%s call=%s download=%s",
            ctx.user.id,
            tenant,
            cid,
            download,
        )
        return {
            "status": "ready",
            "started": started,
            "url": f"/api/v1/calls/{cid}/recording?stream=true&download={int(download)}",
            "downloads": c.downloads,
        }
    if not settings.recording_bucket:
        raise HTTPException(503, "Recording bucket offline.")
    params = {
        "Bucket": settings.recording_bucket,
        "Key": cc.object_key(tenant, cid),
        "ResponseCacheControl": "private, no-store",
    }
    if download:
        params["ResponseContentDisposition"] = f'attachment; filename="call-{cid}.ogg"'
    link = cc.bucket().generate_presigned_url(
        "get_object", Params=params, ExpiresIn=600
    )
    log.info(
        "Recording access user=%s tenant=%s call=%s download=%s",
        ctx.user.id,
        tenant,
        cid,
        download,
    )
    return {
        "status": "ready",
        "url": link,
        "started": started,
        "downloads": c.downloads,
    }


def audio_response(audio, requested, download):
    total = len(audio)
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "private, no-store"}
    if download:
        headers["Content-Disposition"] = 'attachment; filename="call.ogg"'
    if requested:
        match = re.fullmatch(r"bytes=(\d{0,12})-(\d{0,12})", requested)
        if not match or not any(match.groups()):
            raise HTTPException(416, "Invalid recording range")
        first, last = match.groups()
        start = int(first) if first else max(0, total - int(last))
        end = min(total - 1, int(last)) if first and last else total - 1
        if start > end:
            raise HTTPException(
                416, "Range unavailable", headers={"Content-Range": f"bytes */{total}"}
            )
        headers["Content-Range"] = f"bytes {start}-{end}/{total}"
        audio = audio[start : end + 1]
    return Response(
        audio,
        status_code=206 if requested else 200,
        media_type="audio/ogg",
        headers=headers,
    )
