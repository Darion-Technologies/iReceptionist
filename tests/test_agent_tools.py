import json
from pathlib import Path

import pytest

from ireceptionist.agent import (
    CallContextState,
    RealEstateReceptionistAgent,
    ReceptionistToolset,
    evaluate_qualification,
)
from ireceptionist.agent.pipeline import build_llm, build_stt, build_tts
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
