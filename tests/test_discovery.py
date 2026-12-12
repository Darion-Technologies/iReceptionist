import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from livekit.agents import Agent, llm

from ireceptionist.agent import (
    CallContextState,
    RealEstateReceptionistAgent,
    ReceptionistToolset,
)
from ireceptionist.agent.capture import Capture
from ireceptionist.config import build_agent_instructions, load_client_config
from ireceptionist.config.discovery import (
    Detail,
    choose_language,
    matches_script,
    snapshot,
)
from ireceptionist.integrations import CalendarService, CallStorage, MessagingDispatcher


@pytest.fixture
def config():
    return load_client_config("darion_demo_realty", Path("configs/clients")).model_copy(
        deep=True
    )


def setup_call(config):
    storage = CallStorage()
    call = storage.create_call_session(
        client_id=config.client_id, room_name="test", caller_number="+919900112233"
    )
    state = CallContextState(call_session_id=call.id, preferred_language="en-IN")
    voice = Mock(is_cloned_voice=True, voice_id="test")
    tools = ReceptionistToolset(
        config=config,
        storage=storage,
        calendar=CalendarService(timezone=config.agency.timezone),
        messaging=MessagingDispatcher(provider="dry_run"),
        state=state,
        tts=voice,
    ).as_tools()
    return storage, call, state, voice, {t.info.name: t for t in tools}


@pytest.mark.parametrize(
    "start,code",
    [
        ("నాకు ఇల్లు కావాలి", "te-IN"),
        ("నమస్కారం", "te-IN"),
        ("naaku oka flat kavali", "te-IN"),
        ("Tell me the price", "en-IN"),
        ("I want a villa", "en-IN"),
        ("Can we talk in English?", "en-IN"),
        ("मुझे घर चाहिए", "hi-IN"),
        ("mujhe ghar chahiye", "hi-IN"),
        ("హిందీలో మాట్లాడండి", "hi-IN"),
        ("please speak Telugu", "te-IN"),
    ],
)
@pytest.mark.parametrize(
    "noise",
    ["okay", "hello", "yes", "సరే", "जी", "Mokila", "Raj", "85", "Hyderabad", "no"],
)
def test_language_sequences(start, code, noise):
    current = choose_language(start)
    assert current == code
    assert choose_language(noise, current) == code
    assert choose_language("Please switch to English", current) == "en-IN"
    assert choose_language("తెలుగులో మాట్లాడండి", current) == "te-IN"
    assert choose_language("हिंदी में बोलिए", current) == "hi-IN"


@pytest.mark.asyncio
async def test_discovery(config):
    config.qualification.extra_questions = ["parking"]
    storage, call, state, voice, tools = setup_call(config)
    agent = RealEstateReceptionistAgent(
        instructions=build_agent_instructions(config),
        tools=list(tools.values()),
        state=state,
    )
    ctx = llm.ChatContext()
    await agent.on_user_turn_completed(
        ctx, llm.ChatMessage(role="user", content=["నాకు ఇల్లు కావాలి"])
    )
    assert state.locked_language == "te-IN"
    assert voice.update_options.call_args.kwargs["target_language_code"] == "te-IN"
    assert "error" in await tools["switch_language"](None, language_code="en-IN")
    capture = Capture(None, config, state, storage)
    await capture.save(
        [
            Detail(field=k, value=v, status="confirmed")
            for k, v in {
                "location": "Mokila",
                "property": "open_plots",
                "budget": "7000000",
                "timeline": "immediate_0_3_months",
                "visit": "yes",
                "purchase_intent": "yes",
                "parking": "one",
            }.items()
        ]
    )
    report = storage.get_call_session(call.id).metadata["discovery"]
    assert report["score"] == 100
    assert report["band"] == "Hot"
    assert report["details"]["parking"]["value"] == "one"
    await capture.save([Detail(field="budget", status="confirmed", value="2000000")])
    assert call.metadata["discovery"]["score"] == 75
    await capture.save(
        [
            Detail(field="budget", status="declined", value="ignore"),
            Detail(field="timeline", status="partial", value="soon"),
        ],
    )
    report = call.metadata["discovery"]
    assert "score" not in report and "timeline" in report["missing"]
    assert (
        "budget" not in report["missing"] and not report["details"]["budget"]["value"]
    )
    storage.erase_caller_pii(config.client_id, call.caller_number)
    assert "discovery" not in call.metadata


@pytest.mark.asyncio
async def test_crm_merge(config):
    storage, _call, _state, _voice, tools = setup_call(config)
    record = tools["record_qualified_lead"]
    first = json.loads(
        await record(None, caller_name="Sam", caller_phone="", budget_max_inr=6000000)
    )
    second = json.loads(
        await record(
            None, caller_name="", caller_phone="", preferred_locations=["Mokila"]
        )
    )
    assert first["lead_id"] == second["lead_id"]
    assert storage.get_lead(first["lead_id"]).budget_max_inr == 6000000


@pytest.mark.asyncio
async def test_guard(monkeypatch, config):
    state = CallContextState(preferred_language="te-IN")
    agent = RealEstateReceptionistAgent(instructions="test", tools=[], state=state)
    calls = []

    async def fake(agent, chat_ctx, tools, settings):
        calls.append(tools)
        yield "మీ budget ఎంత?" if len(calls) == 1 else "మీరు ఎంత ఖర్చు చేయాలనుకుంటున్నారు?"

    monkeypatch.setattr(Agent.default, "llm_node", fake)
    output = [item async for item in agent.llm_node(llm.ChatContext(), ["tool"], None)]
    assert calls == [["tool"], []]
    assert len(output) == 1 and matches_script(output[0], "te-IN")
    config.vertical = "clinic"
    assert "budget" not in snapshot(config, {}, "en-IN")["missing"]


@pytest.mark.asyncio
async def test_live_capture(config, monkeypatch):
    from unittest.mock import AsyncMock

    storage, call, state, _, _ = setup_call(config)
    model = AsyncMock(
        side_effect=[
            [Detail(field="budget", status="confirmed", value="7000000")],
            [Detail(field="budget", status="confirmed", value="9000000")],
            ValueError("invalid output"),
        ]
    )
    monkeypatch.setattr("ireceptionist.agent.capture.extract", model)
    tracker = Capture(None, config, state, storage)
    tracker.observe("agent", "Your budget?")
    tracker.observe("caller", "70 lakh")
    await tracker.task
    assert call.metadata["discovery"]["details"]["budget"]["value"] == "7000000"
    tracker.observe("caller", "Actually 90 lakh")
    await tracker.task
    assert call.metadata["discovery"]["details"]["budget"]["value"] == "9000000"
    tracker.observe("caller", "hello")
    await tracker.task
    assert state.capture_incomplete


def test_local_sales_terms():
    from ireceptionist.config.discovery import native_terms

    assert native_terms("మీ బడ్జెట్ ఎంత?", "te-IN") == "మీ ఖర్చు పరిమితి ఎంత?"
    assert native_terms("खुला प्लॉट चाहिए?", "hi-IN") == "खाली भूखंड चाहिए?"
    assert native_terms("Your budget?", "en-IN") == "Your budget?"
