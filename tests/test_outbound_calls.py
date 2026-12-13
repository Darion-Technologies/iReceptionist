"""Tests for Option A outbound AI voice calls (Plivo -> LiveKit SIP -> Voice Agent)."""

from __future__ import annotations

import base64
import hashlib
import hmac
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Self

import httpx
import pytest
from fastapi.testclient import TestClient

from ireceptionist.agent.voice_agent import (
    _extract_outbound_context,
    build_outbound_opening_greeting,
)
from ireceptionist.api.app import create_app
from ireceptionist.api.deps import (
    get_auth_storage,
    get_billing_storage,
    get_operations_storage,
    get_storage,
    get_support_storage,
    get_telephony_storage,
    get_whatsapp_storage,
)
from ireceptionist.api.telephony import (
    build_plivo_hangup_xml,
    build_plivo_outbound_sip_xml,
)
from ireceptionist.config import (
    build_agent_instructions,
    load_client_config,
    save_client_config,
)
from ireceptionist.integrations.messaging import MessagingDispatcher
from ireceptionist.integrations.telephony_storage import (
    DIDConflictError,
    TelephonyStorage,
)
from ireceptionist.operations import (
    OperationsStorage,
    StructuredActionProposal,
    execute_due_workflows,
    submit_action_proposal,
)
from ireceptionist.settings import get_settings


def _sign_plivo_v2(url: str, nonce: str, auth_token: str) -> str:
    digest = hmac.new(
        auth_token.encode("utf-8"),
        f"{url}{nonce}".encode(),
        hashlib.sha256,
    ).digest()
    return base64.b64encode(digest).decode("ascii")


def _clear_dep_caches() -> None:
    get_settings.cache_clear()
    for dep in (
        get_storage,
        get_auth_storage,
        get_billing_storage,
        get_support_storage,
        get_operations_storage,
        get_telephony_storage,
        get_whatsapp_storage,
    ):
        dep.cache_clear()


def test_outbound_storage_crud_and_did_resolution(tmp_path: Path) -> None:
    store = TelephonyStorage(sqlite_path=tmp_path / "outbound.db")
    store.sync_numbers([{"e164_number": "+918031178575", "provider": "plivo"}])
    store.claim_number("tenant_a", e164_number="+918031178575", branch_id="br-hyd", max_dids=1)

    did, branch = store.resolve_tenant_outbound_did("tenant_a")
    assert did == "+918031178575"
    assert branch == "br-hyd"

    with pytest.raises(DIDConflictError):
        store.resolve_tenant_outbound_did("tenant_b", preferred_did="+918031178575")

    rec = store.create_outbound_call(
        client_id="tenant_a",
        from_did=did,
        to_phone="9876543210",
        branch_id=branch,
        purpose="missed_call_callback",
        caller_name="Ramesh Rao",
        language="te-IN",
        prompt_context={"summary": "Follow up on missed call"},
        fallback_to_messaging=True,
        fallback_message="Sorry we missed you!",
    )
    assert rec.status == "queued"
    assert rec.to_phone == "+919876543210"
    assert rec.language == "te-IN"

    updated = store.update_outbound_call(
        rec.id,
        client_id="tenant_a",
        status="in_progress",
        plivo_request_uuid="req-123",
        plivo_call_uuid="call-456",
        duration_seconds=42,
    )
    assert updated is not None
    assert updated.status == "in_progress"
    assert updated.plivo_call_uuid == "call-456"
    assert updated.duration_seconds == 42

    listed = store.list_outbound_calls("tenant_a")
    assert len(listed) == 1
    assert listed[0].id == rec.id


def test_outbound_xml_and_agent_prompt_helpers() -> None:
    xml_out = build_plivo_outbound_sip_xml(
        sip_uri="sip:darion@sip.livekit.cloud",
        caller_id="+919876543210",
        outbound_id="ob-123",
        client_id="darion_demo_realty",
        called_did="+918031178575",
        branch_id="br-1",
        time_limit=600,
    )
    assert 'timeLimit="600"' in xml_out
    assert "X-Call-Direction=outbound" in xml_out
    assert "X-Outbound-ID=ob-123" in xml_out
    assert "X-Client-ID=darion_demo_realty" in xml_out
    assert "X-Called-DID=+918031178575" in xml_out
    assert "X-Branch-ID=br-1" in xml_out
    assert "<Hangup/>" in build_plivo_hangup_xml()

    fake_ctx = SimpleNamespace(
        room=SimpleNamespace(
            remote_participants={
                "p1": SimpleNamespace(
                    identity="sip_callee",
                    attributes={
                        "sip.h.x-call-direction": "outbound",
                        "sip.h.x-outbound-id": "ob-123",
                    },
                )
            }
        )
    )
    assert _extract_outbound_context(fake_ctx) == ("outbound", "ob-123")
    assert _extract_outbound_context(
        SimpleNamespace(room=SimpleNamespace(remote_participants={})),
        {"outbound_call_id": "ob-meta"},
    ) == ("outbound", "ob-meta")

    greeting = build_outbound_opening_greeting(
        agency_name="Darion Realty",
        agent_name="Kavya",
        caller_name="Ramesh Rao",
        purpose="missed_call_callback",
    )
    assert "Hello Ramesh" in greeting
    assert "Darion Realty" in greeting
    assert "missed your call" in greeting

    cfg = load_client_config("darion_demo_realty", Path("configs/clients"))
    instructions = build_agent_instructions(
        cfg,
        caller_phone="+919876543210",
        call_direction="outbound",
        outbound_context={
            "purpose": "visit_reminder",
            "caller_name": "Priya",
            "summary": "Site visit tomorrow at 11 AM",
        },
    )
    assert "CALL DIRECTION: OUTBOUND CALL" in instructions
    assert "visit reminder" in instructions
    assert "Priya" in instructions
    assert "Site visit tomorrow at 11 AM" in instructions


@pytest.mark.asyncio
async def test_plivo_outbound_api_webhooks_and_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    configs_dir = tmp_path / "clients"
    base_cfg = load_client_config("darion_demo_realty", Path("configs/clients"))
    tenant_cfg = base_cfg.model_copy(
        update={
            "client_id": "tenant_ob",
            "agency": base_cfg.agency.model_copy(
                update={"name": "Outbound Realty", "failover_agent_phone": "+919900112233"}
            ),
            "integrations": base_cfg.integrations.model_copy(update={"telephony_did": ""}),
        }
    )
    save_client_config(tenant_cfg, configs_dir)

    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("AUTH_MODE", "open")
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "app.db"))
    monkeypatch.setenv("CLIENT_CONFIGS_DIR", str(configs_dir))
    monkeypatch.setenv("LIVEKIT_SIP_TRUNK_URI", "sip:darion@sip.livekit.cloud")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://ireceptionist.example")
    monkeypatch.setenv("PLIVO_AUTH_ID", "MA_TEST_OB")
    monkeypatch.setenv("PLIVO_AUTH_TOKEN", "plivo-ob-secret-token")
    _clear_dep_caches()

    plivo_requests: list[dict[str, Any]] = []

    class FakeAsyncClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> Self:
            return self

        async def __aexit__(self, *args: object) -> None:
            pass

        async def post(self, url: str, headers: dict[str, str], json: dict[str, Any]) -> httpx.Response:
            plivo_requests.append({"url": url, "json": json})
            return httpx.Response(
                201,
                json={"request_uuid": "plivo-req-999"},
                request=httpx.Request("POST", url),
            )

    monkeypatch.setattr("ireceptionist.integrations.telephony_provisioning.httpx.AsyncClient", FakeAsyncClient)

    fallback_alerts: list[tuple[str, str]] = []

    async def fake_send_alert(self: MessagingDispatcher, *, recipient_phone: str, message: str) -> bool:
        fallback_alerts.append((recipient_phone, message))
        return True

    monkeypatch.setattr(MessagingDispatcher, "send_system_alert", fake_send_alert)

    app = create_app()
    client = TestClient(app)

    settings = get_settings()
    t_store = get_telephony_storage(settings, get_storage(settings))
    t_store.sync_numbers([{"e164_number": "+918031178575", "provider": "plivo"}])
    t_store.claim_number("tenant_ob", e164_number="+918031178575", branch_id="br-1", max_dids=1)

    # 1. Self-dial blocked
    bad_self = client.post(
        "/api/v1/clients/tenant_ob/telephony/outbound-call",
        json={"to_phone": "+918031178575", "respect_calling_hours": False},
    )
    assert bad_self.status_code == 422

    # 2. Initiate outbound call
    res = client.post(
        "/api/v1/clients/tenant_ob/telephony/outbound-call",
        json={
            "to_phone": "+919876543210",
            "purpose": "missed_call_callback",
            "caller_name": "Ananya",
            "language": "en-IN",
            "context_summary": "Missed inbound inquiry",
            "fallback_to_messaging": True,
            "fallback_message": "Hi Ananya, we tried calling you back from Outbound Realty.",
            "respect_calling_hours": False,
        },
    )
    assert res.status_code == 201
    body = res.json()
    oid = body["outbound_call"]["id"]
    assert body["outbound_call"]["plivo_request_uuid"] == "plivo-req-999"
    assert len(plivo_requests) == 1
    assert plivo_requests[0]["json"]["answer_url"] == f"https://ireceptionist.example/telephony/plivo/outbound/{oid}"
    assert plivo_requests[0]["json"]["hangup_url"] == f"https://ireceptionist.example/telephony/plivo/outbound/{oid}/status"

    # 3. Missing Plivo signature is rejected
    unauth = client.post(f"/telephony/plivo/outbound/{oid}", data={"CallUUID": "cu-1"})
    assert unauth.status_code == 401

    # 4. Valid signed Plivo answer webhook returns LiveKit SIP XML with outbound headers
    answer_url = f"http://testserver/telephony/plivo/outbound/{oid}"
    nonce = "nonce-1"
    sig = _sign_plivo_v2(answer_url, nonce, "plivo-ob-secret-token")
    ans = client.post(
        f"/telephony/plivo/outbound/{oid}",
        data={"CallUUID": "cu-1"},
        headers={"X-Plivo-Signature-V2": sig, "X-Plivo-Signature-V2-Nonce": nonce},
    )
    assert ans.status_code == 200
    assert "X-Call-Direction=outbound" in ans.text
    assert f"X-Outbound-ID={oid}" in ans.text
    assert "X-Client-ID=tenant_ob" in ans.text
    assert "X-Branch-ID=br-1" in ans.text

    # 5. Status webhook with no-answer dispatches messaging fallback exactly once
    status_url = f"http://testserver/telephony/plivo/outbound/{oid}/status"
    sig_status = _sign_plivo_v2(status_url, "nonce-2", "plivo-ob-secret-token")
    st1 = client.post(
        f"/telephony/plivo/outbound/{oid}/status",
        data={"CallUUID": "cu-1", "CallStatus": "no-answer", "HangupCause": "NO_ANSWER", "Duration": "0"},
        headers={"X-Plivo-Signature-V2": sig_status, "X-Plivo-Signature-V2-Nonce": "nonce-2"},
    )
    assert st1.status_code == 200
    assert st1.json()["status"] == "no_answer"
    assert st1.json()["fallback_sent"] is True
    assert len(fallback_alerts) == 1

    # Duplicate terminal webhook does not double-send fallback
    st2 = client.post(
        f"/telephony/plivo/outbound/{oid}/status",
        data={"CallUUID": "cu-1", "CallStatus": "no-answer", "HangupCause": "NO_ANSWER", "Duration": "0"},
        headers={"X-Plivo-Signature-V2": sig_status, "X-Plivo-Signature-V2-Nonce": "nonce-2"},
    )
    assert st2.status_code == 200
    assert st2.json()["fallback_sent"] is False
    assert len(fallback_alerts) == 1

    # 6. test-call with place_live_call creates an outbound_calls record
    tc = client.post(
        "/api/v1/clients/tenant_ob/telephony/test-call",
        json={"to_phone": "+919876543211", "place_live_call": True},
    )
    assert tc.status_code == 200
    assert tc.json()["live_call_initiated"] is True
    assert tc.json()["outbound_id"]
    assert len(plivo_requests) == 2

    # 7. Paused subscription returns 402 on API and <Hangup/> on webhook
    b_store = get_billing_storage(settings)
    b_store.update_subscription("tenant_ob", status="paused")
    blocked = client.post(
        "/api/v1/clients/tenant_ob/telephony/outbound-call",
        json={"to_phone": "+919876543210", "respect_calling_hours": False},
    )
    assert blocked.status_code == 402
    ans_paused = client.post(
        f"/telephony/plivo/outbound/{oid}",
        data={"CallUUID": "cu-1"},
        headers={"X-Plivo-Signature-V2": sig, "X-Plivo-Signature-V2-Nonce": nonce},
    )
    assert ans_paused.status_code == 200
    assert "<Hangup/>" in ans_paused.text


@pytest.mark.asyncio
async def test_workflow_engine_voice_and_quiet_hours_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ireceptionist.settings import AppSettings

    configs_dir = tmp_path / "clients"
    configs_dir.mkdir(parents=True, exist_ok=True)
    cfg = load_client_config("darion_demo_realty", Path("configs/clients"))
    save_client_config(cfg, configs_dir)

    settings = AppSettings(
        _env_file=None,
        app_env="test",
        auth_mode="open",
        client_configs_dir=configs_dir,
        database_url="",
        public_base_url="https://ireceptionist.example",
        plivo_auth_id="MA_TEST",
        plivo_auth_token="tok_test",
        livekit_sip_trunk_uri="sip:darion@sip.livekit.cloud",
        messaging_provider="dry_run",
        outbound_call_start_hour=9,
        outbound_call_end_hour=21,
    )
    db_path = str(tmp_path / "wf_voice.db")
    ops_store = OperationsStorage(sqlite_path=db_path)
    t_store = TelephonyStorage(sqlite_path=db_path)
    t_store.sync_numbers([{"e164_number": "+918031178575", "provider": "plivo"}])
    t_store.claim_number("darion_demo_realty", e164_number="+918031178575", max_dids=1)

    plivo_calls: list[dict[str, Any]] = []

    async def fake_place_call(
        _settings: AppSettings,
        *,
        outbound_id: str,
        to_phone: str,
        from_did: str,
        time_limit: int = 600,
    ) -> dict[str, Any]:
        plivo_calls.append({"outbound_id": outbound_id, "to": to_phone, "from": from_did})
        return {"initiated": True, "outbound_id": outbound_id, "request_uuid": "req-wf-1"}

    monkeypatch.setattr(
        "ireceptionist.integrations.telephony_provisioning.place_plivo_outbound_call",
        fake_place_call,
    )

    msg_alerts: list[str] = []

    class FakeDispatcher:
        async def send_system_alert(self, *, recipient_phone: str, message: str) -> bool:
            msg_alerts.append(f"{recipient_phone}:{message}")
            return True

    # 1. During IST calling hours (14:00 IST = 08:30 UTC), voice_then_messaging places Plivo call
    tomorrow = datetime.now(UTC) + timedelta(days=1)
    wf1, _ = submit_action_proposal(
        client_id="darion_demo_realty",
        proposal=StructuredActionProposal(
            workflow_type="missed_call_callback",
            customer_phone="+919848011223",
            message_summary="Missed call recovery callback",
            channel="voice_then_messaging",
        ),
        ops_storage=ops_store,
    )
    res1 = await execute_due_workflows(
        ops_storage=ops_store,
        settings=settings,
        dispatcher=FakeDispatcher(),  # type: ignore[arg-type]
        telephony_store=t_store,
        client_id="darion_demo_realty",
        config_by_client={"darion_demo_realty": cfg},
        reference_now=tomorrow.replace(hour=8, minute=30),
    )
    assert res1["completed"] == 1
    assert len(plivo_calls) == 1
    assert len(msg_alerts) == 0
    ob_list = t_store.list_outbound_calls("darion_demo_realty")
    assert len(ob_list) == 1
    assert ob_list[0].workflow_run_id == wf1.id

    # 2. Outside IST calling hours (23:30 IST = 18:00 UTC), voice_then_messaging falls back to messaging
    wf2, _ = submit_action_proposal(
        client_id="darion_demo_realty",
        proposal=StructuredActionProposal(
            workflow_type="nurture_followup",
            customer_phone="+919848099887",
            message_summary="Quiet hours followup",
            channel="voice_then_messaging",
        ),
        ops_storage=ops_store,
    )
    res2 = await execute_due_workflows(
        ops_storage=ops_store,
        settings=settings,
        dispatcher=FakeDispatcher(),  # type: ignore[arg-type]
        telephony_store=t_store,
        client_id="darion_demo_realty",
        config_by_client={"darion_demo_realty": cfg},
        reference_now=tomorrow.replace(hour=18, minute=0),
    )
    assert res2["completed"] == 1
    assert len(plivo_calls) == 1
    assert len(msg_alerts) == 1
    assert wf2.id


@pytest.mark.asyncio
async def test_overnight_callback_rechecks_opt_out(monkeypatch):
    from ireceptionist.settings import AppSettings

    settings = AppSettings(_env_file=None, database_url="", app_env="test", call_connections_enabled=True,
                           outbound_call_start_hour=9, outbound_call_end_hour=21)
    store = OperationsStorage()
    evening = datetime.now(UTC).replace(hour=18, minute=0) + timedelta(days=1)
    opening = (evening + timedelta(days=1)).replace(hour=3, minute=30, second=0, microsecond=0)
    profile = {"voice_consent": True, "event_id": "evt"}
    monkeypatch.setattr("ireceptionist.operations.engine.lookup", lambda *a: profile)
    job, _ = store.create_workflow_run(
        client_id="demo", workflow_type="missed_call_callback", definition_version="1", opportunity_id=None,
        idempotency_key="overnight", input_payload={"recipient_phone": "+910000000000", "channel": "voice",
            "metadata": {"crm_consent": True, "crm_event": "evt"}},
        action_tier=3, approval_required=False,
    )
    await execute_due_workflows(ops_storage=store, settings=settings, reference_now=evening)
    assert job.attempt_count == 0 and job.scheduled_for == opening
    assert not store.list_outcomes("demo")
    profile["do_not_contact"] = True
    await execute_due_workflows(ops_storage=store, settings=settings, reference_now=opening)
    assert job.state == "cancelled" and job.attempt_count == 0


@pytest.mark.parametrize("duration", [6, 45], ids=["silence", "voicemail"])
def test_connection_alone_never_proves_acknowledgement(duration):
    from ireceptionist.agent.voice_agent import _record_outbound_connection

    store = OperationsStorage()
    _record_outbound_connection(store, "demo", "wf", None, "ob", "session", duration)
    evidence, = store.list_outcomes("demo")
    assert evidence.stage == "action_delivered"
    assert evidence.confidence == "low"
