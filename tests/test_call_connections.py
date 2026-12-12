import os
from datetime import UTC, datetime
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException, Response

from ireceptionist.api.routes.connections import recording, validate
from ireceptionist.integrations import call_connections as cc
from ireceptionist.integrations.storage import CallStorage
from ireceptionist.settings import AppSettings


def sample():
    return SimpleNamespace(
        id=str(uuid4()),
        client_id="sales",
        caller_number="+12025550100",
        room_name="test",
        ended_at=None,
        started_at=datetime.now(UTC),
        metadata={
            "discovery": {
                "details": {
                    "name": {"status": "confirmed", "value": "Sam"},
                    "budget": {"status": "declined", "value": "0"},
                }
            }
        },
    )


def test_fields():
    call = sample()
    data = cc.fields(call, "https://example.org")
    assert data["name"] == "Sam" and "budget" not in data and call.id in data["review"]
    assert cc.object_key("other", call.id) != cc.object_key("sales", call.id)


def test_history_matching(monkeypatch):
    call = sample()
    s = SimpleNamespace(livekit_cloud_project="p_test", livekit_session_token="test")
    get = Mock()
    monkeypatch.setattr(httpx, "get", get)
    row = {"sessionId": "RM_12", "roomName": "test"}
    get.return_value.raise_for_status.return_value.json.return_value = {
        "items": [row, row]
    }
    assert cc.cloud_recording(s, call) is None
    get.return_value.raise_for_status.return_value.json.side_effect = [
        {"items": [row]},
        {"url": "https://example.org/audio"},
    ]
    assert cc.cloud_recording(s, call)[0].endswith("audio")
    assert "RM_12/recording-url" in get.call_args.args[0]


def test_recording_access():
    s = AppSettings(
        _env_file=None,
        call_connections_enabled=True,
        auth_mode="enforced",
        database_url="postgresql://unused",
    )
    call = sample()
    store = Mock()
    store.get_call_session.return_value = call
    ctx = SimpleNamespace(
        user=SimpleNamespace(
            global_role="client", id="x", phone_verified_at=datetime.now(UTC)
        ),
        memberships=[],
    )
    with pytest.raises(HTTPException) as exc:
        recording(call.id, s, store, ctx, Response())
    assert exc.value.status_code == 403
    call.caller_number = "ERASED"
    with pytest.raises(HTTPException) as exc:
        recording(call.id, s, store, ctx, Response())
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_signature(monkeypatch):
    monkeypatch.setattr(
        cc,
        "_resolve_outbound_webhook",
        lambda _: (httpx.URL("https://example.com/test"), "93.184.216.34"),
    )
    post = AsyncMock(return_value=Mock())
    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    config = cc.Connection(
        provider="webhook", token="secret" * 6, mapping={"summary": "Notes"}
    )
    await cc.deliver(config, {"call_id": "1", "phone": "123", "summary": "test"})
    kwargs = post.call_args.kwargs
    assert b"Notes" in kwargs["content"] and b"123" not in kwargs["content"]
    assert (
        "X-Signature" in kwargs["headers"] and "Authorization" not in kwargs["headers"]
    )


@pytest.mark.parametrize(
    "provider,destination",
    [
        ("zoho", "com@evil.org"),
        ("leadsquared", "example.com"),
        ("sheets", "../../"),
        ("webhook", "https://127.0.0.1"),
    ],
)
def test_destination(provider, destination):
    with pytest.raises(ValueError):
        validate(
            cc.Connection(provider=provider, destination=destination, token="token" * 8)
        )


@pytest.mark.skipif(
    not os.getenv("DISPOSABLE_CALL_TEST_DSN"), reason="Requires isolated test postgres"
)
@pytest.mark.asyncio
async def test_queue_and_archive(monkeypatch, tmp_path):
    s = AppSettings(
        _env_file=None,
        app_env="test",
        database_url=os.environ["DISPOSABLE_CALL_TEST_DSN"],
        recording_bucket="private",
        credential_encryption_key="unit-test-encryption-key",
        call_connections_enabled=True,
    )
    cfg = cc.Connection(
        provider="webhook",
        destination="https://example.com",
        token="test" * 10,
        archive=True,
    )
    cc.save_connection(s, "sales", cfg)
    assert cc.connection(s, "sales")[1] == cfg
    assert cc.connection(s, "other")[1].provider == "off"
    store = CallStorage(database_url=s.database_url)
    call = store.create_call_session(
        client_id="sales", room_name=uuid4().hex, caller_number="+12025550100"
    )
    client = Mock()
    monkeypatch.setattr(cc, "bucket", lambda: client)
    cc.archive(s, call, cfg, BytesIO(b"OggSsample"), call.started_at.timestamp())
    assert client.put_object.called
    cc.query(
        s,
        "sales",
        "INSERT INTO audio_import(client_id,call_id) VALUES(%s,%s)",
        ("sales", call.id),
    )
    cc.import_next(s, store)
    assert not cc.query(s, "sales", "SELECT * FROM audio_import")
    cc.finish(s, call, None)
    cc.finish(s, call, None)
    job = cc.claim(s)[0]
    assert not cc.claim(s)
    send = AsyncMock(side_effect=TimeoutError)
    monkeypatch.setattr(cc, "deliver", send)
    await cc.dispatch(s, store, job)
    assert cc.query(s, "sales", "SELECT status FROM call_delivery") == [("queued",)]
    store.erase_caller_pii("sales", call.caller_number)
    cc.cleanup(s)
    assert client.delete_object.called
    await cc.dispatch(s, store, job)
    assert send.await_count == 1
    s.recording_bucket = ""
    s.recording_directory = tmp_path
    s.auth_mode = "enforced"
    local = store.create_call_session(
        client_id="sales", room_name=uuid4().hex, caller_number="+12025550101"
    )
    cc.archive(
        s, local, cfg, BytesIO(b"OggSprivate_audio"), local.started_at.timestamp()
    )
    path = cc.local_path(s, "sales", local.id)
    assert b"private_audio" not in path.read_bytes()
    admin = SimpleNamespace(user=SimpleNamespace(global_role="superadmin", id="admin"))
    result = recording(
        local.id, s, store, admin, Response(), stream=True, range_header="bytes=4-10"
    )
    assert result.status_code == 206 and result.body == b"private"
    with pytest.raises(HTTPException) as denied:
        recording(local.id, s, store, admin, Response(), download=True)
    assert denied.value.status_code == 403
    store.delete_call_session(local.id)
    cc.cleanup(s)
    assert not path.exists()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "provider,root",
    [
        ("hubspot", "phone_key"),
        ("zoho", "in"),
        ("sell.do", ""),
        ("sheets", "document_key"),
    ],
)
async def test_provider_mapping(monkeypatch, provider, root):
    response = Mock()
    response.raise_for_status.return_value.json.return_value = {
        "data": [{"status": "success"}]
    }
    post = AsyncMock(return_value=response)
    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    c = cc.Connection(
        provider=provider,
        destination=root,
        token="secret",
        mapping={"summary": "Description"},
    )
    validate(c)
    await cc.deliver(
        c, {"phone": "+12025550100", "call_id": "call", "summary": "Visit scheduled"}
    )
    assert "Visit scheduled" in str(post.call_args.kwargs["json"])
    assert "secret" not in post.call_args.args[0]
