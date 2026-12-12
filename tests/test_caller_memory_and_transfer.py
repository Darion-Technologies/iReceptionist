"""Tests for caller phone extraction, returning-caller memory, booking lookup, and live SIP transfer."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from ireceptionist.agent.tools import (
    CallContextState,
    ReceptionistToolset,
)
from ireceptionist.agent.voice_agent import _extract_caller_phone, _parse_sip_phone
from ireceptionist.config.loader import build_agent_instructions
from ireceptionist.config.schema import (
    AgencyProfile,
    ClientConfig,
    ClientIntegrations,
    OperatingHours,
)
from ireceptionist.integrations.calendar import CalendarService
from ireceptionist.integrations.messaging import MessagingDispatcher
from ireceptionist.integrations.storage import CallStorage
from ireceptionist.settings import AppSettings


def _cfg(**int_kwargs) -> ClientConfig:
    return ClientConfig(
        client_id="demo",
        agency=AgencyProfile(
            name="Darion Realty",
            city="Hyderabad",
            timezone="Asia/Kolkata",
            operating_hours=OperatingHours(weekdays="00:00-23:59", weekends="00:00-23:59"),
            failover_agent_name="Pavan",
            failover_agent_phone="+919876543210",
        ),
        integrations=ClientIntegrations(**int_kwargs),
    )


def _tool_by_name(tools: list, name: str):
    return next(t for t in tools if getattr(t, "__name__", "") == name or getattr(getattr(t, "info", None), "name", "") == name)


def test_parse_and_extract_caller_phone():
    assert _parse_sip_phone("<sip:+917702856454@sip.plivo.com>") == "+917702856454"
    assert _parse_sip_phone("7702856454") == "+917702856454"

    ctx_sip = SimpleNamespace(
        room=SimpleNamespace(
            name="call-room",
            remote_participants={
                "p1": SimpleNamespace(
                    identity="sip_user",
                    attributes={"sip.from": "<sip:+919876543210@trunk.example>"},
                )
            },
        )
    )
    assert _extract_caller_phone(ctx_sip) == "+919876543210"

    ctx_meta = SimpleNamespace(room=SimpleNamespace(name="web-demo", remote_participants={}))
    assert _extract_caller_phone(ctx_meta, {"caller_phone": "9848012345"}) == "+919848012345"


def test_returning_caller_memory_and_prompt_injection():
    store = CallStorage()
    sess = store.create_call_session(
        client_id="demo",
        room_name="room-1",
        caller_number="+917702856454",
        called_did="+918000000001",
    )
    store.append_transcript(call_session_id=sess.id, speaker="caller", content="Looking for a villa in Tellapur")
    store.update_call_metadata(sess.id, {"call_summary": "Asked about Darion Crest Villas in Tellapur"})
    lead = store.save_lead(
        client_id="demo",
        caller_name="",
        caller_phone="+917702856454",
        budget_min_inr=None,
        budget_max_inr=None,
        preferred_locations=["Tellapur"],
        asset_category="gated_villas",
        acquisition_timeline="immediate",
        qualification_status="qualified",
        call_session_id=sess.id,
    )
    start = datetime.now(UTC) + timedelta(days=1)
    store.reserve_booking(
        client_id="demo",
        project_name="Darion Crest Villas",
        scheduled_start=start,
        scheduled_end=start + timedelta(minutes=45),
        calendar_event_id="evt-1",
        lead_id=lead.id,
        call_session_id=sess.id,
        confirmation_status="confirmed",
    )

    profile = store.find_returning_caller("demo", "7702856454")
    assert profile is not None
    assert profile.upcoming_booking is not None
    assert profile.upcoming_booking.project_name == "Darion Crest Villas"
    assert len(profile.recent_calls) == 1
    assert "Darion Crest Villas" in profile.recent_calls[0]["summary"]

    prompt = build_agent_instructions(_cfg(), caller_phone="+917702856454", returning_caller=profile)
    assert "Darion Crest Villas" in prompt
    assert "Previous call log summary" in prompt


async def test_check_my_bookings_and_recall_previous_calls_and_phone_memory():
    store = CallStorage()
    prev = store.create_call_session(
        client_id="demo", room_name="room-old", caller_number="+917702856454", called_did="+9180"
    )
    store.update_call_metadata(prev.id, {"call_summary": "Discussed Mokila plots"})
    start = datetime.now(UTC) + timedelta(days=2)
    store.reserve_booking(
        client_id="demo",
        project_name="Darion Meadows",
        scheduled_start=start,
        scheduled_end=start + timedelta(minutes=45),
        calendar_event_id="evt-2",
        call_session_id=prev.id,
        confirmation_status="confirmed",
    )

    cur = store.create_call_session(
        client_id="demo", room_name="room-cur", caller_number="", called_did="+9180"
    )
    state = CallContextState(call_session_id=cur.id, caller_phone="")
    toolset = ReceptionistToolset(
        config=_cfg(),
        storage=store,
        calendar=CalendarService(),
        messaging=MessagingDispatcher(provider="dry_run"),
        state=state,
    )
    tools = toolset.as_tools()
    check_bookings = _tool_by_name(tools, "check_my_bookings")
    recall_calls = _tool_by_name(tools, "recall_previous_calls")

    # Caller gives 10-digit number; tool remembers normalized E.164 on state and DB session
    res_bk = json.loads(await check_bookings(None, caller_phone="7702856454"))
    assert state.caller_phone == "+917702856454"
    assert store.get_call_session(cur.id).caller_number == "+917702856454"
    assert len(res_bk["bookings"]) == 1
    assert res_bk["bookings"][0]["project_name"] == "Darion Meadows"

    res_calls = json.loads(await recall_calls(None))
    assert len(res_calls["previous_calls"]) == 1
    assert "Mokila plots" in res_calls["previous_calls"][0]["summary"]


async def test_transfer_call_to_human_fallbacks_and_live_sip(monkeypatch):
    store = CallStorage()
    sess = store.create_call_session(
        client_id="demo", room_name="room-t", caller_number="+917702856454", called_did="+9180"
    )
    settings = AppSettings(
        _env_file=None,
        livekit_url="https://lk.example.com",
        livekit_api_key="key",
        livekit_api_secret="sec",
    )

    # 1. Browser call (no SIP participant) -> callback_logged
    state_web = CallContextState(call_session_id=sess.id, caller_phone="+917702856454", room_name="room-t")
    transfer_web = _tool_by_name(
        ReceptionistToolset(
            config=_cfg(),
            storage=store,
            calendar=CalendarService(),
            messaging=MessagingDispatcher(provider="dry_run"),
            state=state_web,
            settings=settings,
        ).as_tools(),
        "transfer_call_to_human",
    )
    out_web = json.loads(await transfer_web(None, reason="Needs discount"))
    assert out_web["status"] == "callback_logged"

    # 2. Live SIP call -> transfers via LiveKitAPI
    called = {}

    class _FakeSip:
        async def transfer_sip_participant(self, req):
            called["room"] = req.room_name
            called["identity"] = req.participant_identity
            called["to"] = req.transfer_to

    class _FakeLK:
        def __init__(self, **kwargs):
            self.sip = _FakeSip()

        async def aclose(self):
            called["closed"] = True

    import livekit.api as lk_api

    monkeypatch.setattr(lk_api, "LiveKitAPI", _FakeLK)
    state_sip = CallContextState(
        call_session_id=sess.id,
        caller_phone="+917702856454",
        room_name="room-t",
        sip_participant_identity="sip_+917702856454",
    )
    transfer_sip = _tool_by_name(
        ReceptionistToolset(
            config=_cfg(),
            storage=store,
            calendar=CalendarService(),
            messaging=MessagingDispatcher(provider="dry_run"),
            state=state_sip,
            settings=settings,
        ).as_tools(),
        "transfer_call_to_human",
    )
    out_sip = json.loads(await transfer_sip(None, reason="Wants to speak with manager"))
    assert out_sip["status"] == "transferred"
    assert called == {
        "room": "room-t",
        "identity": "sip_+917702856454",
        "to": "tel:+919876543210",
        "closed": True,
    }
