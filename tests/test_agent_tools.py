import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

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


@pytest.mark.asyncio
async def test_voice_booking_pending_calendar_reconciliation_does_not_notify() -> None:
    config = load_client_config("darion_demo_realty", Path("configs/clients"))
    store = CallStorage()
    messaging = MessagingDispatcher(provider="dry_run")
    calendar = CalendarService(timezone=config.agency.timezone)
    start = (datetime.now(ZoneInfo(config.agency.timezone)) + timedelta(days=3)).replace(
        hour=11, minute=0, second=0, microsecond=0
    )
    tools = {
        tool.info.name: tool
        for tool in ReceptionistToolset(
            config=config,
            storage=store,
            calendar=calendar,
            messaging=messaging,
            state=CallContextState(),
            app_env="production",
        ).as_tools()
    }
    response = json.loads(
        await tools["book_site_visit"](
            None,
            project_name="Darion Meadows",
            visit_start_iso=start.isoformat(),
            prospect_name="Test Caller",
            prospect_phone="+919900112233",
        )
    )

    assert response["confirmation_status"] == "reconciliation_required"
    assert response["whatsapp_dispatched"] is response["sms_dispatched"] is False
    assert messaging.sent_messages == []
    assert store.list_bookings(config.client_id)[0].confirmation_status == "reconciliation_required"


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
    assert esc_res["status"] == "logged"
    assert esc_res["staff_notified"] is False
    assert esc_res["agent_name"] == "Pavan Darivemula"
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
        def __init__(self, chat_items: list[object]) -> None:
            self.session = _FakeSession()
            self.speech_handle = type("Speech", (), {"chat_items": chat_items})()
            self.waited = False

        async def wait_for_playout(self) -> None:
            self.waited = True

    # Case 1: Model calls end_call without prior spoken text -> queues farewell + drains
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
    res1 = json.loads(
        await tools1["end_call"](
            ctx1, reason="caller_goodbye", farewell_message="Take care, bye!"
        )
    )
    assert res1 == {"status": "hanging_up", "reason": "caller_goodbye"}
    assert state1.hangup_requested is True
    assert ctx1.waited is True
    assert ctx1.session.said == [("Take care, bye!", False)]
    assert ctx1.session.shutdown_drain == [True]

    # Case 2: Model already spoke goodbye in the turn -> skips duplicate say, drains & closes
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
    ctx2 = _FakeCtx(chat_items=[spoken_msg])
    res2 = json.loads(await tools2["end_call"](ctx2, reason="completed"))
    assert res2 == {"status": "hanging_up", "reason": "completed"}
    assert ctx2.session.said == []
    assert ctx2.session.shutdown_drain == [True]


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
    assert cloned_tts._opts.pace == 1.04

    # Default bulbul:v4-flash speaker switches cleanly with Telugu prosody tuning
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
    assert te_res == {"language_code": "te-IN", "speaker": "pooja_te_conversation"}
    assert tts_inst._opts.pace == 1.08
    assert tts_inst._opts.pitch == 0.08
    assert tts_inst._opts.loudness == 1.2

    hi_res = json.loads(await tools["switch_language"](None, language_code="hi-IN"))
    assert hi_res == {"language_code": "hi-IN", "speaker": "simran_hi_sales"}

    assert is_caller_farewell("సరే ఉంటానండీ") is True
    assert is_caller_closing("సరే అండీ థాంక్యూ") is True
    assert is_caller_closing("ठीक है जी धन्यवाद") is True
    assert is_agent_farewell("చాలా సంతోషం అండీ, take care, bye అండీ!") is True


@pytest.mark.asyncio
async def test_production_voice_does_not_use_unverified_clone_id() -> None:
    from ireceptionist.agent.sarvam_clone_tts import SarvamClonedVoiceTTS

    config = load_client_config("darion_demo_realty", Path("configs/clients"))
    config.voice_pipeline.tts_voice = "svc-test-unverified"
    settings = AppSettings(_env_file=None, app_env="production", sarvam_api_key="test-sarvam")
    tts = build_tts(config.voice_pipeline, settings)
    assert not isinstance(tts, SarvamClonedVoiceTTS)
    tools = {
        tool.info.name: tool
        for tool in ReceptionistToolset(
            config=config,
            storage=CallStorage(),
            calendar=CalendarService(timezone=config.agency.timezone),
            messaging=MessagingDispatcher(provider="dry_run"),
            state=CallContextState(),
            tts=tts,
            app_env="production",
        ).as_tools()
    }
    switched = json.loads(await tools["switch_language"](None, language_code="en-IN"))
    assert switched["speaker"] == "simran_en_sales"
