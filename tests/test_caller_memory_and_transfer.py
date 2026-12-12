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


def test_browser_ids_are_not_caller_numbers():
    participant = SimpleNamespace(identity="web-a1b23c", attributes={})
    room = SimpleNamespace(name="demo-realty-12345678", remote_participants={"web": participant})
    assert _extract_caller_phone(SimpleNamespace(room=room), {"source": "web_demo"}) == ""
    assert _parse_sip_phone("web-a1b23c") == ""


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


async def test_language_preference_memory_and_fast_in_call_whatsapp():
    import asyncio

    store = CallStorage()
    prev = store.create_call_session(
        client_id="demo", room_name="room-lang", caller_number="+917702856454", called_did="+9180"
    )
    store.update_call_metadata(prev.id, {"preferred_language": "te-IN", "call_summary": "Spoke in Telugu"})

    profile = store.find_returning_caller("demo", "+917702856454")
    assert profile is not None
    assert profile.preferred_language == "te-IN"
    prompt = build_agent_instructions(_cfg(), caller_phone="+917702856454", returning_caller=profile)
    assert "Preferred language on file: te-IN" in prompt

    cur = store.create_call_session(
        client_id="demo", room_name="room-cur2", caller_number="+917702856454", called_did="+9180"
    )
    start = datetime.now(UTC) + timedelta(days=1)
    store.reserve_booking(
        client_id="demo",
        project_name="Darion Crest Villas",
        scheduled_start=start,
        scheduled_end=start + timedelta(minutes=45),
        calendar_event_id="evt-3",
        call_session_id=cur.id,
        confirmation_status="confirmed",
    )
    msg = MessagingDispatcher(provider="dry_run")
    settings = AppSettings(
        _env_file=None,
        msg91_whatsapp_brochure_template="irecep_post_call_brochure",
        msg91_whatsapp_brochure_url="https://example.com/b.pdf",
    )
    state = CallContextState(call_session_id=cur.id, caller_phone="+917702856454")
    fake_tts = SimpleNamespace(
        _opts=SimpleNamespace(model="bulbul:v4-flash"),
        update_options=lambda **kw: None,
    )
    tools = ReceptionistToolset(
        config=_cfg(),
        storage=store,
        calendar=CalendarService(),
        messaging=msg,
        state=state,
        tts=fake_tts,
        settings=settings,
    ).as_tools()

    switch_lang = _tool_by_name(tools, "switch_language")
    await switch_lang(None, language_code="hi-IN")
    assert state.preferred_language == "hi-IN"

    send_now = _tool_by_name(tools, "send_whatsapp_now")
    res = json.loads(await send_now(None, content_type="brochure", project_name="Darion Crest Villas"))
    assert res["status"] == "sending"
    assert state.brochure_sent_in_call is True

    if state.pending_bg_tasks:
        await asyncio.gather(*list(state.pending_bg_tasks))

    assert store.get_call_session(cur.id).metadata["preferred_language"] == "hi-IN"
    assert len(msg.sent_messages) == 1
    assert "https://example.com/b.pdf" in msg.sent_messages[0]["message"]


async def test_past_slot_filtered_and_rejected():
    from zoneinfo import ZoneInfo

    cal = CalendarService(timezone="Asia/Kolkata")
    tz = ZoneInfo("Asia/Kolkata")
    now_ist = datetime.now(tz)
    yesterday = (now_ist - timedelta(days=1)).date()
    assert cal.get_available_slots(target_date=yesterday) == []

    today_slots = cal.get_available_slots(target_date=now_ist.date())
    assert all(slot.start > now_ist for slot in today_slots)

    store = CallStorage()
    state = CallContextState(caller_phone="+917702856454")
    tools = ReceptionistToolset(
        config=_cfg(),
        storage=store,
        calendar=cal,
        messaging=MessagingDispatcher(provider="dry_run"),
        state=state,
    ).as_tools()
    book = _tool_by_name(tools, "book_site_visit")
    past_iso = (now_ist - timedelta(hours=2)).replace(microsecond=0).isoformat()
    res = json.loads(await book(None, project_name="Darion Crest Villas", visit_start_iso=past_iso))
    assert "already passed" in res["error"]
