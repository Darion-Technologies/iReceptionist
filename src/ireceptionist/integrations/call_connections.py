"""Tenant-scoped call archives and durable CRM delivery. Jobs store IDs only."""

import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import shutil
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import SpooledTemporaryFile
from typing import Literal
from uuid import uuid4

import aiohttp
import boto3
import httpx
from botocore.config import Config
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import BaseModel, Field

from ireceptionist.integrations.crypto import decrypt_secret, encrypt_secret
from ireceptionist.integrations.messaging import _resolve_outbound_webhook
from ireceptionist.integrations.pg_pool import pg_connection

log = logging.getLogger(__name__)


class Connection(BaseModel):
    archive: bool = False
    retention: int = Field(30, ge=1, le=365)
    downloads: bool = False
    provider: Literal[
        "off", "webhook", "hubspot", "zoho", "sell.do", "leadsquared", "sheets"
    ] = "off"
    destination: str = Field("", max_length=1000)
    token: str = Field("", max_length=4096)
    mapping: dict[str, str] = Field(default_factory=dict, max_length=40)
    inbound_key: str = Field("", max_length=128)


def key(s):
    return s.credential_encryption_key or s.auth_session_secret


def query(s, tenant, sql, args=()):
    with pg_connection(s.database_url, tenant_id=tenant) as db:
        cur = db.execute(sql, args)
        rows = cur.fetchall() if cur.description else []
        db.commit()
        return rows


def connection(s, tenant):
    if s.call_connections_enabled:
        rows = query(
            s,
            tenant,
            "SELECT revision,config FROM call_connections WHERE client_id=%s",
            (tenant,),
        )
        if rows:
            rev, secret = rows[0]
            return rev, Connection.model_validate_json(decrypt_secret(secret, key(s)))
    return "", Connection()


def delivery_settings(c: Connection):
    # Sheets interprets mapping order as column order.
    return c.provider, c.destination, c.token, tuple(c.mapping.items())


def save_connection(s, tenant, c: Connection | None = None, *, recording=None):
    with pg_connection(s.database_url, tenant_id=tenant) as db:
        # Serialize even the first pair of concurrent saves for this tenant.
        db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("call_connections:" + tenant,))
        row = db.execute(
            "SELECT revision,config FROM call_connections WHERE client_id=%s FOR UPDATE",
            (tenant,),
        ).fetchone()
        old = Connection.model_validate_json(decrypt_secret(row[1], key(s))) if row else Connection()
        if recording is not None:
            c = old.model_copy(update=recording.model_dump())
        if c is None:
            raise ValueError("Missing connection settings")
        rev = row[0] if row and delivery_settings(old) == delivery_settings(c) else uuid4().hex
        db.execute(
            """INSERT INTO call_connections(client_id,revision,config) VALUES (%s,%s,%s)
            ON CONFLICT(client_id) DO UPDATE SET revision=excluded.revision,config=excluded.config""",
            (tenant, rev, encrypt_secret(c.model_dump_json(), key(s))),
        )
        db.execute(
            """UPDATE call_audio a SET expires=LEAST(a.expires,c.started_at+%s*interval '1 day')
            FROM call_sessions c WHERE c.id=a.call_id AND a.client_id=%s AND c.client_id=a.client_id""",
            (c.retention, tenant),
        )
        db.commit()


def phone_hash(s, tenant, phone):
    digits = re.sub(r"\D", "", phone)
    if len(digits) == 10:
        digits = "91" + digits
    if not 10 <= len(digits) <= 15:
        raise ValueError("Invalid phone")
    return hmac.new(
        key(s).encode(), f"{tenant}/{digits}".encode(), "sha256"
    ).hexdigest()


def lookup(s, tenant, phone):
    if not s.call_connections_enabled or not phone:
        return {}
    rows = query(
        s,
        tenant,
        "SELECT data FROM crm_context WHERE client_id=%s AND phone_hash=%s",
        (tenant, phone_hash(s, tenant, phone)),
    )
    return json.loads(decrypt_secret(rows[0][0], key(s))) if rows else {}


def object_key(tenant, cid):
    return f"calls/{hashlib.sha256(tenant.encode()).hexdigest()}/{cid}.ogg"


def bucket():
    return boto3.client(
        "s3",
        config=Config(connect_timeout=3, read_timeout=10, retries={"max_attempts": 1}),
    )


def local_path(s, tenant, cid):
    return s.recording_directory / (
        hashlib.sha256(object_key(tenant, cid).encode()).hexdigest() + ".enc"
    )


def cipher(s):
    return AESGCM(hashlib.sha256(("call-audio:v1:" + key(s)).encode()).digest())


def local_audio(s, tenant, cid):
    blob = local_path(s, tenant, cid).read_bytes()
    return cipher(s).decrypt(blob[:12], blob[12:], object_key(tenant, cid).encode())


def store_file(s, tenant, cid, file):
    if s.recording_bucket:
        bucket().put_object(
            Bucket=s.recording_bucket,
            Key=object_key(tenant, cid),
            Body=file,
            ServerSideEncryption="AES256",
            ContentType="audio/ogg",
        )
        return
    directory = s.recording_directory
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    if shutil.disk_usage(directory).free < 1_500_000_000:
        raise OSError("Insufficient recording space")
    raw = file.read(20_000_001)
    if len(raw) > 20_000_000:
        raise ValueError("Local archive size exceeded")
    nonce = os.urandom(12)
    path = local_path(s, tenant, cid)
    temp = path.with_suffix("." + uuid4().hex)
    try:
        temp.write_bytes(
            nonce + cipher(s).encrypt(nonce, raw, object_key(tenant, cid).encode())
        )
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def remove_file(s, tenant, cid, remote):
    if remote:
        if not s.recording_bucket:
            raise RuntimeError("Recording bucket unavailable")
        bucket().delete_object(Bucket=s.recording_bucket, Key=object_key(tenant, cid))
    else:
        local_path(s, tenant, cid).unlink(missing_ok=True)


def archive(s, call, c, file, started):
    expires = call.started_at + timedelta(days=c.retention)
    if not c.archive or expires <= datetime.now(UTC):
        raise ValueError("Archive unavailable")
    if file.read(4) != b"OggS":
        raise ValueError("Invalid recording")
    file.seek(0)
    store_file(s, call.client_id, call.id, file)
    try:
        rows = query(
            s,
            call.client_id,
            """INSERT INTO call_audio SELECT client_id,id,%s,%s,%s FROM call_sessions
        WHERE client_id=%s AND id=%s AND caller_number IS DISTINCT FROM 'ERASED'
        ON CONFLICT(client_id,call_id) DO UPDATE SET started=excluded.started,expires=excluded.expires,remote=excluded.remote RETURNING call_id""",
            (expires, started, bool(s.recording_bucket), call.client_id, call.id),
        )
        if not rows:
            raise ValueError("Deleted call")
    except Exception:
        remove_file(s, call.client_id, call.id, bool(s.recording_bucket))
        raise


def finish(s, call, report):
    tenant = call.client_id
    rev, c = connection(s, tenant)
    if c.provider != "off" and call.metadata.get("source") != "web_demo":
        query(
            s,
            tenant,
            "INSERT INTO call_delivery(client_id,call_id,revision) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING",
            (tenant, call.id, rev),
        )
    if c.archive and call.metadata.get("archive_enabled") and s.livekit_session_token:
        query(
            s,
            tenant,
            "INSERT INTO audio_import(client_id,call_id,due) VALUES(%s,%s,now()+interval '3 minutes') ON CONFLICT DO NOTHING",
            (tenant, call.id),
        )
    if c.archive and call.metadata.get("archive_enabled"):
        try:
            if not report or not report.audio_recording_path:
                raise FileNotFoundError("Recording unavailable")
            with Path(report.audio_recording_path).open("rb") as file:
                archive(s, call, c, file, report.audio_recording_started_at or call.started_at.timestamp())
        except Exception as exc:  # noqa: BLE001 - persist failures from either archive backend
            log.warning("Recording archive failed for call %s (%s)",call.id,type(exc).__name__)
            query(s,tenant,"""UPDATE call_sessions SET metadata=metadata || '{"recording_error":true}'::jsonb
                WHERE client_id=%s AND id=%s AND caller_number IS DISTINCT FROM 'ERASED'""",(tenant,call.id))



def cloud_recording(s, call):
    if not s.livekit_cloud_project or not s.livekit_session_token:
        return None
    url = f"https://api.livekit.cloud/v0/projects/{s.livekit_cloud_project}/sessions"
    headers = {"Authorization": "Bearer " + s.livekit_session_token}
    sid = call.metadata.get("room_sid")
    if not sid:
        params = {
            "filter.roomName": call.room_name,
            "filter.range.startTime": (
                call.started_at - timedelta(minutes=10)
            ).isoformat(),
            "filter.range.endTime": (
                call.started_at + timedelta(minutes=1)
            ).isoformat(),
        }
        items = (
            httpx.get(url, params=params, headers=headers, timeout=6)
            .raise_for_status()
            .json()["items"]
        )
        matches = [v for v in items if v.get("roomName") == call.room_name]
        if len(matches) != 1:
            return None
        sid = matches[0]["sessionId"]
    if not re.fullmatch("RM_[A-Za-z0-9_-]+", sid):
        return None
    response = httpx.get(
        f"{url}/{sid}/recording-url",
        params={"fileType": "RECORDING_FILE_TYPE_AUDIO", "expirySeconds": 300},
        headers=headers,
        timeout=6,
    )
    if response.status_code == 404:
        return None
    result = response.raise_for_status().json()
    if not result.get("url"):
        return None
    started = result.get("recordingStartedAt")
    return result["url"], datetime.fromisoformat(
        started
    ).timestamp() if started else call.started_at.timestamp()


def import_recording(settings, call, c):
    found = cloud_recording(settings, call)
    if not found:
        return None
    url, started = found
    with (
        SpooledTemporaryFile(max_size=4_000_000) as file,
        httpx.stream("GET", url, timeout=12) as stream,
    ):
        stream.raise_for_status()
        for chunk in stream.iter_bytes():
            if file.tell() + len(chunk) > 150_000_000:
                raise ValueError("Recording too large")
            file.write(chunk)
        archive(settings, call, c, file, started)
    query(settings,call.client_id,"UPDATE call_sessions SET metadata=metadata - 'recording_error' WHERE client_id=%s AND id=%s",(call.client_id,call.id))
    return started


def fields(call, base):
    d = call.metadata.get("discovery", {})
    data = {
        k: v["value"]
        for k, v in d.get("details", {}).items()
        if v["status"] == "confirmed" and k != "phone"
    }
    data.update(
        phone=call.caller_number,
        call_id=call.id,
        summary=call.metadata.get("call_summary", ""),
        language=d.get("language", ""),
        called_at=call.started_at.isoformat(),
        review=f"{base.rstrip('/')}/client/{call.client_id}?section=calls&call={call.id}",
    )
    if not d.get("incomplete") and "score" in d:
        data["score"] = d["score"]
    if call.ended_at:
        data["duration_seconds"] = max(
            0, int((call.ended_at - call.started_at).total_seconds())
        )
    return {k: v for k, v in data.items() if v != ""}


async def deliver(c, data, *, testing=False):
    phone = data["phone"]
    cid = data["call_id"]
    props = {dest: data[src] for src, dest in c.mapping.items() if src in data}
    headers = {"Idempotency-Key": cid, "Authorization": "Bearer " + c.token}
    root = c.destination
    if c.provider == "webhook":
        target, ip = await asyncio.to_thread(_resolve_outbound_webhook, root)
        body = json.dumps(
            {
                "event": "connection.test" if testing else "call.completed",
                "id": cid,
                "data": props if c.mapping else data,
            },
            separators=(",", ":"),
        ).encode()
        stamp = str(int(time.time()))
        signature = hmac.new(
            c.token.encode(), stamp.encode() + b"." + body, "sha256"
        ).hexdigest()
        async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
            res = await client.post(
                target.copy_with(host=ip),
                extensions={"sni_hostname": target.host},
                headers={
                    "Host": target.netloc.decode(),
                    "Content-Type": "application/json",
                    "X-Event-Time": stamp,
                    "X-Signature": signature,
                    "Idempotency-Key": cid,
                },
                content=body,
            )
            res.raise_for_status()
        return
    if c.provider == "hubspot":
        url = "https://api.hubapi.com/crm/v3/objects/contacts/batch/upsert"
        payload = {
            "inputs": [
                {
                    "idProperty": root,
                    "id": phone,
                    "properties": {**props, "phone": phone, root: phone},
                }
            ]
        }
    elif c.provider == "zoho":
        url = f"https://www.zohoapis.{root}/crm/v8/Leads/upsert"
        headers["Authorization"] = "Zoho-oauthtoken " + c.token
        payload = {
            "data": [
                {
                    **({"Last_Name": data["name"]} if data.get("name") else {}),
                    **props,
                    "Phone": phone,
                }
            ],
            "duplicate_check_fields": ["Phone"],
            "trigger": [],
        }
    elif c.provider == "sell.do":
        url = "https://api.sell.do/v1/leads"
        payload = {
            **({"name": data["name"]} if data.get("name") else {}),
            **props,
            "phone": phone,
        }
    elif c.provider == "leadsquared":
        url = f"https://{root}/v2/LeadManagement.svc/Lead.Capture"
        access, secret = c.token.split(":", 1)
        payload = [
            {"Attribute": k, "Value": str(v)}
            for k, v in {**props, "Phone": phone, "SearchBy": "Phone"}.items()
        ]
    elif c.provider == "sheets":
        url = f"https://sheets.googleapis.com/v4/spreadsheets/{root}/values/A:AZ:append?valueInputOption=RAW"
        payload = {
            "values": [
                [
                    cid,
                    phone,
                    *[
                        data.get(k, "")
                        for k in (
                            list(c.mapping) or ["name", "summary", "score", "review"]
                        )
                    ],
                ]
            ]
        }
    else:
        raise ValueError("Disconnected")
    if c.provider == "leadsquared":
        # Avoid httpx INFO request logging for this provider's query-string credentials.
        async with (
            aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8)) as session,
            session.post(
                url,
                params={"accessKey": access, "secretKey": secret},
                json=payload,
                allow_redirects=False,
            ) as response,
        ):
            if (
                response.status != 200
                or (await response.json()).get("Status") != "Success"
            ):
                raise ValueError("Lead capture rejected")
        return
    async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
        result = (
            (await client.post(url, headers=headers, json=payload))
            .raise_for_status()
            .json()
        )
    if (
        (c.provider == "zoho" and result["data"][0]["status"] != "success")
        or result.get("errors")
        or result.get("Status") == "Error"
    ):
        raise ValueError("Provider rejected update")


def claim(s):
    return query(
        s,
        "*",
        """UPDATE call_delivery SET status='sending', attempts=attempts+1,due=now()+interval '2 minutes'
    WHERE (client_id,call_id) IN (SELECT client_id,call_id FROM call_delivery
    WHERE status IN ('queued','sending') AND due<=now() ORDER BY due LIMIT 1 FOR UPDATE SKIP LOCKED)
    RETURNING client_id,call_id::text,revision,attempts""",
    )


async def dispatch(s, storage, job):
    tenant, cid, rev, n = job
    status = "skipped"
    current_rev, c = await asyncio.to_thread(connection, s, tenant)
    call = await asyncio.to_thread(storage.get_call_session, cid)
    if (
        rev == current_rev
        and call
        and call.client_id == tenant
        and call.caller_number != "ERASED"
        and c.provider != "off"
    ):
        try:
            data = fields(call, s.public_base_url)
            bookings = await asyncio.to_thread(
                query,
                s,
                tenant,
                "SELECT project_name, scheduled_start,confirmation_status FROM site_visit_bookings WHERE client_id=%s AND call_session_id=%s ORDER BY created_at DESC LIMIT 1",
                (tenant, cid),
            )
            if bookings:
                project, start, state = bookings[0]
                data.update(
                    appointment_project=project,
                    appointment_time=start.isoformat(),
                    appointment_status=state,
                )
            if c.provider != "webhook":
                phone_hash(s, tenant, data["phone"])
            await deliver(c, data)
            status = "sent"
        except Exception:  # noqa: BLE001
            status = "failed" if n >= 5 or c.provider == "sheets" else "queued"
    await asyncio.to_thread(
        query,
        s,
        tenant,
        "UPDATE call_delivery SET status=%s,due=now()+%s*interval '1 minute' WHERE client_id=%s AND call_id=%s",
        (status, 2 ** min(n, 6), tenant, cid),
    )


def import_next(s, storage):
    jobs = query(
        s,
        "*",
        """UPDATE audio_import SET attempts=attempts+1,due=now()+interval '5 minutes'
        WHERE (client_id,call_id) IN (SELECT client_id,call_id FROM audio_import WHERE due<=now()
        AND attempts<5 ORDER BY due LIMIT 1 FOR UPDATE SKIP LOCKED) RETURNING client_id,call_id::text""",
    )
    if not jobs:
        return
    tenant, cid = jobs[0]
    call = storage.get_call_session(cid)
    _, c = connection(s, tenant)
    if (
        call
        and call.client_id == tenant
        and call.caller_number != "ERASED"
        and c.archive
        and call.metadata.get("archive_enabled") is not False
        and call.started_at + timedelta(days=c.retention) > datetime.now(UTC)
        and not query(
            s,
            tenant,
            "SELECT 1 FROM call_audio WHERE client_id=%s AND call_id=%s",
            (tenant, cid),
        )
        and import_recording(s, call, c) is None
    ):
        return
    query(
        s,
        tenant,
        "DELETE FROM audio_import WHERE client_id=%s AND call_id=%s",
        (tenant, cid),
    )


async def imports(s, storage):
    while True:
        try:
            await asyncio.to_thread(import_next, s, storage)
        except Exception:  # noqa: BLE001
            log.warning("LiveKit import failed")
        await asyncio.sleep(5)


def cleanup(s):
    rows = query(
        s,
        "*",
        """SELECT a.client_id,a.call_id::text,a.remote FROM call_audio a LEFT JOIN call_sessions c ON c.id=a.call_id AND c.client_id=a.client_id
    WHERE a.expires<=now() OR c.id IS NULL OR c.caller_number='ERASED' LIMIT 50""",
    )
    for tenant, cid, remote in rows:
        remove_file(s, tenant, cid, remote)
        query(
            s,
            tenant,
            "DELETE FROM call_audio WHERE client_id=%s AND call_id=%s",
            (tenant, cid),
        )


async def worker(s, storage):
    last = 0
    while True:
        try:
            if time.monotonic() - last > 60 or not last:
                last = time.monotonic()
                await asyncio.to_thread(cleanup, s)
            jobs = await asyncio.to_thread(claim, s)
            if jobs:
                await dispatch(s, storage, jobs[0])
                continue
        except Exception:  # noqa: BLE001
            log.warning("Connection worker unavailable")
        await asyncio.sleep(5)
