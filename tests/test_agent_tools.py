import json
from pathlib import Path

import pytest

from ireceptionist.agent import (
    CallContextState,
    RealEstateReceptionistAgent,
    ReceptionistToolset,
    evaluate_qualification,
)
from ireceptionist.agent.pipeline import build_llm, build_stt, build_tts, build_vad
from ireceptionist.agent.voice_agent import (
    is_agent_farewell,
    is_caller_closing,
    is_caller_farewell,
    normalize_spoken_text,
    spoken_text_transform,
)
from ireceptionist.config import build_agent_instructions, load_client_config
from ireceptionist.integrations import CalendarService, CallStorage, MessagingDispatcher
from ireceptionist.settings import AppSettings


def test_evaluate_qualification_boundaries() -> None:
    cfg = load_client_config("darion_demo_realty", Path("configs/clients"))

    status, _ = evaluate_qualification(
        config=cfg,
        budget_max_inr=3_500_000,
        preferred_locations=["Mokila"],
        acquisition_timeline="immediate_0_3_months",
    )
    assert status == "unqualified"

    status, _ = evaluate_qualification(
        config=cfg,
        budget_max_inr=7_500_000,
        preferred_locations=["Banjara Hills"],
        acquisition_timeline="immediate_0_3_months",
    )
    assert status == "nurture"

    status, _ = evaluate_qualification(
        config=cfg,
        budget_max_inr=7_500_000,
        preferred_locations=["Mokila"],
        acquisition_timeline="exploratory_12_plus_months",
    )
    assert status == "nurture"

    status, _ = evaluate_qualification(
        config=cfg,
        budget_max_inr=7_500_000,
        preferred_locations=["Mokila"],
        acquisition_timeline="immediate_0_3_months",
    )
    assert status == "qualified"


@pytest.mark.asyncio
async def test_receptionist_toolset_end_to_end() -> None:
    cfg = load_client_config("darion_demo_realty", Path("configs/clients"))
    storage = CallStorage()
    session = storage.create_call_session(
        client_id=cfg.client_id,
        room_name="test-room-1",
        caller_number="+919900112233",
    )
    calendar = CalendarService(timezone=cfg.agency.timezone)
    messaging = MessagingDispatcher(provider="dry_run")
    state = CallContextState(call_session_id=session.id, caller_phone="+919900112233")

    toolset = ReceptionistToolset(
        config=cfg,
        storage=storage,
        calendar=calendar,
        messaging=messaging,
        state=state,
    )
    tools_by_name = {tool.info.name: tool for tool in toolset.as_tools()}

    lead_res = json.loads(
        await tools_by_name["record_qualified_lead"](
            None,
            caller_name="Ananya Reddy",
            caller_phone="+919900112233",
            budget_min_inr=5_500_000,
            budget_max_inr=8_000_000,
            preferred_locations=["Mokila"],
            asset_category="open_plots",
            acquisition_timeline="immediate_0_3_months",
        )
    )
    assert lead_res["qualification_status"] == "qualified"

    avail_res = json.loads(
        await tools_by_name["check_calendar_availability"](
            None, visit_date="2026-12-20"
        )
    )
    assert len(avail_res["available_slots"]) > 0
    first_slot_iso = avail_res["available_slots"][0]["start_iso"]

    book_res = json.loads(
        await tools_by_name["book_site_visit"](
            None,
            project_name="Darion Meadows",
            visit_start_iso=first_slot_iso,
            prospect_name="Ananya Reddy",
            prospect_phone="+919900112233",
        )
    )
    assert book_res["whatsapp_dispatched"] is True
    assert book_res["sms_dispatched"] is True
    assert len(storage.list_bookings(cfg.client_id)) == 1
    assert len(messaging.sent_messages) == 4

    # Local DB overlap check blocks double booking even on a fresh CalendarService
    fresh_toolset = ReceptionistToolset(
        config=cfg,
        storage=storage,
        calendar=CalendarService(timezone=cfg.agency.timezone),
        messaging=messaging,
        state=state,
    )
    fresh_tools = {t.info.name: t for t in fresh_toolset.as_tools()}
    overlap_res = json.loads(
        await fresh_tools["book_site_visit"](
            None,
            project_name="Darion Meadows",
            visit_start_iso=first_slot_iso,
            prospect_name="Second Caller",
            prospect_phone="+919900112244",
        )
    )
    assert "error" in overlap_res
    assert len(storage.list_bookings(cfg.client_id)) == 1

    esc_res = json.loads(
        await tools_by_name["request_human_callback"](
            None,
            reason="Caller requested corner-plot price negotiation.",
        )
    )
    assert esc_res["status"] == "escalated"
    assert esc_res["assigned_agent"] == "Pavan Darivemula"
    assert len(storage.get_transcript(session.id)) == 1

    agent = RealEstateReceptionistAgent(
        instructions=build_agent_instructions(cfg),
        tools=toolset.as_tools(),
    )
    assert agent is not None


def test_pipeline_factory_instantiates_plugins() -> None:
    cfg = load_client_config("darion_demo_realty", Path("configs/clients"))
    settings = AppSettings(
        deepgram_api_key="test-dg",
        groq_api_key="test-groq",
        openai_api_key="test-oai",
        sarvam_api_key="test-sarvam",
        cartesia_api_key="test-cartesia",
        eleven_api_key="test-eleven",
    )
    assert build_stt(cfg.voice_pipeline, settings) is not None
    assert build_llm(cfg.voice_pipeline, settings) is not None
    assert build_tts(cfg.voice_pipeline, settings) is not None

    alt = cfg.voice_pipeline.model_copy(
        update={
            "stt_provider": "groq",
            "stt_model": "whisper-large-v3-turbo",
            "llm_provider": "openai",
            "llm_model": "gpt-4o-mini",
            "tts_provider": "cartesia",
            "tts_voice": "f786b574-daa5-4673-aa0c-cbe3e8534c02",
        }
    )
    assert build_stt(alt, settings) is not None
    assert build_llm(alt, settings) is not None
    assert build_tts(alt, settings) is not None
    assert build_vad() is not None


def test_normalize_spoken_text_indian_units() -> None:
    assert normalize_spoken_text("₹1.45 Cr for a 4BHK, 2400 sq ft") == (
        "1.45 crores for a 4 B H K, 2400 square feet"
    )
    assert normalize_spoken_text("₹48 Lakhs, 200 sq yds, HMDA approved") == (
        "48 lakhs, 200 square yards, H M D A approved"
    )


@pytest.mark.asyncio
async def test_spoken_text_transform_handles_chunk_boundaries() -> None:
    async def _chunks():
        for part in ["It is ₹1.45 ", "Cr for 2400 ", "sq ft and 3 ", "BHK."]:
            yield part

    collected = "".join([out async for out in spoken_text_transform(_chunks())])
    assert collected == "It is 1.45 crores for 2400 square feet and 3 B H K."


@pytest.mark.asyncio
async def test_end_call_hangup_behavior() -> None:
    cfg = load_client_config("darion_demo_realty", Path("configs/clients"))
    storage = CallStorage()
    call_rec = storage.create_call_session(
        client_id=cfg.client_id,
        room_name="hangup-room-1",
        caller_number="+919900112233",
    )
    calendar = CalendarService(timezone=cfg.agency.timezone)
    messaging = MessagingDispatcher(provider="dry_run")

    class _FakeSession:
        def __init__(self) -> None:
            self.said: list[tuple[str, bool]] = []
            self.shutdown_drain: list[bool] = []

        def say(self, text: str, *, allow_interruptions: bool = True) -> None:
            self.said.append((text, allow_interruptions))

        def shutdown(self, *, drain: bool = True) -> None:
            self.shutdown_drain.append(drain)

    class _FakeCtx:
        def __init__(
            self,
            chat_items: list[object],
            *,
            items_on_playout: list[object] | None = None,
        ) -> None:
            self.session = _FakeSession()
            self.speech_handle = type("Speech", (), {"chat_items": chat_items})()
            self._items_on_playout = items_on_playout
            self.waited = False

        async def wait_for_playout(self) -> None:
            self.waited = True
            if self._items_on_playout is not None:
                self.speech_handle.chat_items = self._items_on_playout

    # Case 1: Model calls end_call without prior spoken text -> queues farewell once, returns None (no post-tool LLM reply)
    state1 = CallContextState(call_session_id=call_rec.id, caller_phone="+919900112233")
    tools1 = {
        t.info.name: t
        for t in ReceptionistToolset(
            config=cfg,
            storage=storage,
            calendar=calendar,
            messaging=messaging,
            state=state1,
        ).as_tools()
    }
    ctx1 = _FakeCtx(chat_items=[])
    res1 = await tools1["end_call"](
        ctx1, reason="caller_goodbye", farewell_message="Take care, bye!"
    )
    assert res1 is None
    assert state1.hangup_requested is True
    assert ctx1.waited is True
    assert ctx1.session.said == [("Take care, bye!", False)]
    assert ctx1.session.shutdown_drain == [True]
    # Calling end_call a second time in the same call is a no-op (never repeats goodbye)
    assert await tools1["end_call"](ctx1, reason="caller_goodbye", farewell_message="Take care, bye!") is None
    assert ctx1.session.said == [("Take care, bye!", False)]

    # Case 2: Model speaks in parallel and populates chat_items only once wait_for_playout finishes -> skips duplicate say
    state2 = CallContextState(call_session_id=call_rec.id, caller_phone="+919900112233")
    tools2 = {
        t.info.name: t
        for t in ReceptionistToolset(
            config=cfg,
            storage=storage,
            calendar=calendar,
            messaging=messaging,
            state=state2,
        ).as_tools()
    }
    spoken_msg = type("Msg", (), {"role": "assistant", "text_content": "Thanks, bye!"})()
    ctx2 = _FakeCtx(chat_items=[], items_on_playout=[spoken_msg])
    res2 = await tools2["end_call"](ctx2, reason="completed", farewell_message="Thanks, bye!")
    assert res2 is None
    assert ctx2.waited is True
    assert ctx2.session.said == []
    assert ctx2.session.shutdown_drain == [True]


def test_webrtc_noise_suppression_processor_and_pipeline_defaults() -> None:
    from livekit import rtc

    from ireceptionist.agent.pipeline import (
        WebRtcNoiseSuppressionProcessor,
        build_stt,
        build_vad,
    )
    from ireceptionist.config.schema import VoicePipelineProfile
    from ireceptionist.settings import AppSettings

    proc = WebRtcNoiseSuppressionProcessor()
    assert proc.enabled is True
    # 50ms frame at 24kHz mono (1200 samples = 2400 bytes) -> sliced into 5 x 10ms frames cleanly
    frame_50ms = rtc.AudioFrame(
        data=b"\x01\x00" * 1200,
        sample_rate=24000,
        num_channels=1,
        samples_per_channel=1200,
    )
    cleaned = proc._process(frame_50ms)
    assert cleaned.samples_per_channel == 1200
    assert cleaned.sample_rate == 24000
    assert cleaned.data.nbytes == 2400

    # Verify Sarvam STT uses normal VAD sensitivity and VAD defaults filter noise cleanly
    stt_inst = build_stt(
        VoicePipelineProfile(stt_provider="sarvam", stt_model="saaras:v4", stt_language="unknown"),
        AppSettings(sarvam_api_key="test-key"),
    )
    assert stt_inst._opts.high_vad_sensitivity is False
    assert build_vad() is not None


def test_farewell_detection_from_real_call_patterns() -> None:
    assert is_caller_farewell("Okay okay. Okay, thank you. Okay, thank you. Bye.") is True
    assert is_caller_farewell("Okay, thank you, bye.") is True
    assert is_caller_farewell("సరే బై") is True
    assert is_caller_farewell("Bye, what is the price?") is False
    assert is_caller_closing("No no no, thank you.") is True
    assert is_caller_closing("Okay thank you, what about Tellapur?") is False
    assert (
        is_agent_farewell("సరే, సరే. మీకు ఎప్పుడు కావాలన్నా మళ్ళీ call చేయండి. Bye!")
        is True
    )
    assert (
        is_agent_farewell("You're welcome Pawan గారు, రేపు కలుద్దాం. Have a great day!")
        is True
    )
    assert is_agent_farewell("Sure, would you like to visit tomorrow?") is False


@pytest.mark.asyncio
async def test_placeholder_guard_and_returning_caller_memory(tmp_path: Path) -> None:
    cfg = load_client_config("darion_demo_realty", Path("configs/clients"))
    storage = CallStorage(sqlite_path=str(tmp_path / "memory.db"))
    first_call = storage.create_call_session(
        client_id=cfg.client_id,
        room_name="call-sip-1",
        caller_number="+917702856454",
    )
    calendar = CalendarService(timezone=cfg.agency.timezone)
    messaging = MessagingDispatcher(provider="dry_run")
    state = CallContextState(
        call_session_id=first_call.id,
        caller_phone="+917702856454",
    )
    tools = {
        t.info.name: t
        for t in ReceptionistToolset(
            config=cfg,
            storage=storage,
            calendar=calendar,
            messaging=messaging,
            state=state,
        ).as_tools()
    }

    # Placeholder phone/name must fall back to caller ID rather than storing "Not provided".
    await tools["record_qualified_lead"](
        None,
        caller_name="Pawan Darivemula",
        caller_phone="Not provided",
        budget_max_inr=25_000_000,
        preferred_locations=["Tellapur"],
        asset_category="gated_villas",
        acquisition_timeline="immediate_0_3_months",
    )
    assert state.caller_phone == "+917702856454"

    # Next call from the same number remembers the caller's name & prior interest.
    returning = storage.find_returning_caller(cfg.client_id, "7702856454")
    assert returning is not None
    assert returning.caller_name == "Pawan Darivemula"
    assert returning.preferred_locations == ["Tellapur"]

    # After DPDP erasure, placeholder "[redacted]" must not be recalled.
    storage.erase_caller_pii(cfg.client_id, "+917702856454")
    assert storage.find_returning_caller(cfg.client_id, "+917702856454") is None


@pytest.mark.asyncio
async def test_switch_language_telugu_prosody_and_multilingual_farewells() -> None:
    from ireceptionist.agent.sarvam_clone_tts import SarvamClonedVoiceTTS

    cfg = load_client_config("darion_demo_realty", Path("configs/clients"))
    settings = AppSettings(sarvam_api_key="test-sarvam")

    # Cloned svc-* voice keeps the exact same voice_id across language switches
    cloned_profile = cfg.voice_pipeline.model_copy(
        update={"tts_voice": "svc-dd99f103-51dd-481a-85d0-9b7e862d7a4b"}
    )
    cloned_tts = build_tts(cloned_profile, settings)
    assert isinstance(cloned_tts, SarvamClonedVoiceTTS)
    assert cloned_tts.voice_id == "svc-dd99f103-51dd-481a-85d0-9b7e862d7a4b"
    cloned_tools = {
        t.info.name: t
        for t in ReceptionistToolset(
            config=cfg,
            storage=CallStorage(),
            calendar=CalendarService(timezone=cfg.agency.timezone),
            messaging=MessagingDispatcher(provider="dry_run"),
            state=CallContextState(),
            tts=cloned_tts,
        ).as_tools()
    }
    cloned_te = json.loads(
        await cloned_tools["switch_language"](None, language_code="te-IN")
    )
    assert cloned_te == {
        "language_code": "te-IN",
        "speaker": "svc-dd99f103-51dd-481a-85d0-9b7e862d7a4b",
    }
    assert cloned_tts._opts.target_language_code == "te-IN"
    assert cloned_tts._opts.pace == 1.0

    # Default bulbul:v4-flash speaker preserves the exact same English voice & calm prosody for Telugu and Hindi
    tts_inst = build_tts(cfg.voice_pipeline, settings)
    tools = {
        t.info.name: t
        for t in ReceptionistToolset(
            config=cfg,
            storage=CallStorage(),
            calendar=CalendarService(timezone=cfg.agency.timezone),
            messaging=MessagingDispatcher(provider="dry_run"),
            state=CallContextState(),
            tts=tts_inst,
        ).as_tools()
    }
    te_res = json.loads(await tools["switch_language"](None, language_code="te-IN"))
    assert te_res == {"language_code": "te-IN", "speaker": "simran_en_sales"}
    assert tts_inst._opts.pace == 1.0
    assert tts_inst._opts.pitch == 0.0
    assert tts_inst._opts.loudness == 1.0

    hi_res = json.loads(await tools["switch_language"](None, language_code="hi-IN"))
    assert hi_res == {"language_code": "hi-IN", "speaker": "simran_en_sales"}

    assert is_caller_farewell("సరే ఉంటానండీ") is True
    assert is_caller_closing("సరే అండీ థాంక్యూ") is True
    assert is_caller_closing("ठीक है जी धन्यवाद") is True
    assert is_agent_farewell("చాలా సంతోషం అండీ, take care, bye అండీ!") is True


def test_pipeline_with_fallback_wraps_sarvam_when_spare_keys_exist() -> None:
    from livekit.agents import llm as lk_llm
    from livekit.agents import stt as lk_stt
    from livekit.agents import tts as lk_tts

    from ireceptionist.agent.pipeline import (
        build_llm_with_fallback,
        build_stt_with_fallback,
        build_tts_with_fallback,
    )

    cfg = load_client_config("darion_demo_realty", Path("configs/clients"))
    settings = AppSettings(
        _env_file=None,
        deepgram_api_key="test-dg",
        groq_api_key="test-groq",
        sarvam_api_key="test-sarvam",
    )
    stt_inst = build_stt_with_fallback(cfg.voice_pipeline, settings)
    llm_inst = build_llm_with_fallback(cfg.voice_pipeline, settings)
    session_tts, primary_tts = build_tts_with_fallback(cfg.voice_pipeline, settings)

    assert isinstance(stt_inst, lk_stt.FallbackAdapter)
    assert isinstance(llm_inst, lk_llm.FallbackAdapter)
    assert isinstance(session_tts, lk_tts.FallbackAdapter)
    assert hasattr(primary_tts, "update_options")

    # Without spare keys, primary instances are returned directly.
    sarvam_only = AppSettings(
        _env_file=None,
        sarvam_api_key="test-sarvam",
        deepgram_api_key="",
        groq_api_key="",
        openai_api_key="",
        cartesia_api_key="",
        eleven_api_key="",
    )
    solo_tts, solo_primary = build_tts_with_fallback(cfg.voice_pipeline, sarvam_only)
    assert solo_tts is solo_primary
    assert not isinstance(build_stt_with_fallback(cfg.voice_pipeline, sarvam_only), lk_stt.FallbackAdapter)
    assert not isinstance(build_llm_with_fallback(cfg.voice_pipeline, sarvam_only), lk_llm.FallbackAdapter)


@pytest.fixture(params=["memory", "sqlite"])
def visit_tools(request, tmp_path):
    cfg = load_client_config("darion_demo_realty", Path("configs/clients"))
    storage = CallStorage(sqlite_path=str(tmp_path / "visits.db") if request.param == "sqlite" else "")
    phone = "+919900112233"
    session = storage.create_call_session(client_id=cfg.client_id, room_name="book-first", caller_number=phone)
    state = CallContextState(call_session_id=session.id, caller_phone=phone)
    calendar = CalendarService(timezone=cfg.agency.timezone)
    messaging = MessagingDispatcher(provider="dry_run")
    tools = ReceptionistToolset(config=cfg, storage=storage, calendar=calendar, messaging=messaging, state=state)

    async def run(name="book_site_visit", **kwargs):
        if name == "book_site_visit":
            kwargs.setdefault("visit_start_iso", "2099-01-02T11:00:00+05:30")
            kwargs.update(project_name="Meadows", prospect_name="Ananya")
        return json.loads(await by_name[name](None, **kwargs))

    by_name = {tool.info.name: tool for tool in tools.as_tools()}
    return run, storage, calendar, messaging, state


@pytest.mark.asyncio
async def test_booking_first_qualification_and_agent_only_delivery(visit_tools, monkeypatch):
    from unittest.mock import AsyncMock

    from ireceptionist.integrations.messaging import ConfirmationReport, DispatchResult

    run, storage, _, messaging, state = visit_tools
    state.last_lead_id = "historical"
    report = ConfirmationReport([DispatchResult("sms", "+919000000000", True, "fake")])
    monkeypatch.setattr(messaging, "send_visit_confirmations", AsyncMock(return_value=report))
    result = await run()
    await run("record_qualified_lead", caller_name="Ananya", caller_phone=state.caller_phone)
    assert storage.get_booking(result["booking_id"]).lead_id == state.recorded_lead_id
    assert len(storage.list_leads()) == 1
    assert not result["sms_dispatched"]
    assert "sent" not in result["instruction"].lower()


@pytest.mark.asyncio
async def test_booking_calendar_timeout(visit_tools, monkeypatch):
    from unittest.mock import Mock

    run, _, calendar, _, _ = visit_tools
    monkeypatch.setattr(calendar, "book_site_visit", Mock(side_effect=TimeoutError))
    result = await run()
    assert result["confirmation_status"] == "reconciliation_required"
    assert "pending" in result["instruction"].lower()


@pytest.mark.asyncio
async def test_calendar_rejected_cancel_keeps_booking(visit_tools, monkeypatch):
    from unittest.mock import Mock

    run, storage, calendar, _, _ = visit_tools
    booking = await run()
    monkeypatch.setattr(calendar, "cancel_event", Mock(side_effect=PermissionError))
    result = await run("cancel_site_visit", booking_id=booking["booking_id"])
    assert "error" in result
    assert storage.get_booking(booking["booking_id"]).confirmation_status == "confirmed"


@pytest.mark.asyncio
async def test_simultaneous_moves_patch_once(visit_tools, monkeypatch):
    import asyncio
    from unittest.mock import Mock

    run, _, calendar, _, _ = visit_tools
    first = await run()
    second = await run(visit_start_iso="2099-01-03T11:00:00+05:30")
    patch = Mock(wraps=calendar.reschedule_event)
    monkeypatch.setattr(calendar, "reschedule_event", patch)
    results = await asyncio.gather(*(
        run("reschedule_site_visit", booking_id=b["booking_id"], new_start_iso="2099-01-04T11:00:00+05:30")
        for b in (first, second)
    ))
    assert sum("error" in r for r in results) == 1
    assert patch.call_count == 1


@pytest.mark.asyncio
async def test_move_reconciles_unknown_result_before_retry(visit_tools, monkeypatch):
    from datetime import datetime
    from unittest.mock import Mock

    run, storage, calendar, _, _ = visit_tools
    first = await run()
    target = "2099-01-04T11:00:00+05:30"
    start = datetime.fromisoformat(target)
    booking = storage.get_booking(first["booking_id"])
    end = start + (booking.scheduled_end - booking.scheduled_start)
    patch = Mock(side_effect=TimeoutError)
    lookup = Mock(side_effect=[TimeoutError(), (start, end)])
    monkeypatch.setattr(calendar, "reschedule_event", patch)
    monkeypatch.setattr(calendar, "event_times", lookup, raising=False)
    move = {"booking_id": booking.id, "new_start_iso": target}
    assert "error" in await run("reschedule_site_visit", **move)
    assert "error" in await run(visit_start_iso=target)
    assert "error" in await run()
    assert (await run("reschedule_site_visit", **move))["confirmation_status"] == "rescheduled"
    assert patch.call_count == 1


@pytest.mark.parametrize(("action", "status"), [("both", 422), ("cancel", 503), ("delete", 503)])
def test_live_booking_requires_calendar_to_cancel(action, status, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from fastapi import HTTPException

    from ireceptionist.api.routes import booking_routes as routes

    storage = CallStorage()
    start = datetime(2099, 1, 1, tzinfo=UTC)
    booking = storage.reserve_booking(
        client_id="missing_calendar_client", project_name="Meadows", scheduled_start=start,
        scheduled_end=start + timedelta(hours=1), calendar_event_id="live-event", confirmation_status="confirmed",
    )
    settings = AppSettings(_env_file=None, auth_mode="disabled", database_url="")
    monkeypatch.setattr(routes, "require_visit_manage_access", lambda **kwargs: None)
    monkeypatch.setattr(routes, "_require_client_admin", lambda *args: None)
    with pytest.raises(HTTPException) as error:
        if action == "delete":
            routes.delete_booking(booking.id, settings, storage, None)
        else:
            payload = routes.BookingStatusPatch(
                confirmation_status="cancelled",
                scheduled_start=(start + timedelta(days=1)).isoformat() if action == "both" else None,
            )
            routes.patch_booking(booking.id, None, payload, settings, storage, None, "", "")
    assert error.value.status_code == status
    assert storage.get_booking(booking.id).confirmation_status == "confirmed"


def test_live_calendar_cancel_distinguishes_absence_from_rejection(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    calendar = CalendarService(credentials_file=__file__)
    service = Mock()
    monkeypatch.setattr(calendar, "_build_client", lambda: service)
    failure = PermissionError()
    failure.resp = SimpleNamespace(status=403)
    service.events().delete().execute.side_effect = failure
    with pytest.raises(PermissionError):
        calendar.cancel_event(event_id="live")
    failure.resp.status = 404
    assert calendar.cancel_event(event_id="live") is False


def test_calendar_insert_timeout_checks_preallocated_event(monkeypatch):
    from datetime import UTC, datetime, timedelta
    from unittest.mock import Mock

    calendar = CalendarService(credentials_file=__file__)
    service = Mock()
    monkeypatch.setattr(calendar, "_build_client", lambda: service)
    monkeypatch.setattr(calendar, "_fetch_busy_intervals", lambda **kw: [])
    start = datetime(2099, 1, 1, tzinfo=UTC)
    service.events().insert().execute.side_effect = TimeoutError
    service.events().get().execute.return_value = {
        "start": {"dateTime": start.isoformat()},
        "end": {"dateTime": (start + timedelta(minutes=45)).isoformat()},
    }
    result = calendar.book_site_visit(
        project_name="Meadows", prospect_name="Ananya", prospect_phone="123", start_time=start, event_id="abc123",
    )
    assert result.event_id == "abc123"
    assert service.events().insert.call_args.kwargs["body"]["id"] == result.event_id
    assert service.events().get.call_args.kwargs["eventId"] == result.event_id
