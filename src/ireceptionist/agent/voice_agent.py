"""LiveKit voice agent entrypoint for 24/7 inbound reception and qualification."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from dotenv import load_dotenv
from livekit import agents
from livekit.agents import Agent, AgentSession

from ireceptionist.agent.pipeline import build_llm, build_stt, build_tts, build_vad
from ireceptionist.agent.tools import CallContextState, ReceptionistToolset
from ireceptionist.config import (
    build_agent_instructions,
    load_client_config,
    resolve_client_by_did,
)
from ireceptionist.integrations import CalendarService, CallStorage, MessagingDispatcher
from ireceptionist.integrations.billing_storage import BillingStorage
from ireceptionist.settings import get_settings

load_dotenv()
logger = logging.getLogger(__name__)


class RealEstateReceptionistAgent(Agent):
    """Voice receptionist agent configured per-client."""

    def __init__(self, *, instructions: str, tools: list) -> None:
        super().__init__(instructions=instructions, tools=tools)


def prewarm(proc: agents.JobProcess) -> None:
    """Preload Silero VAD once per worker process so calls answer immediately."""
    proc.userdata["vad"] = build_vad()


def _extract_caller_phone(ctx: agents.JobContext) -> str:
    for participant in ctx.room.remote_participants.values():
        attrs = getattr(participant, "attributes", {}) or {}
        phone = attrs.get("sip.phoneNumber") or attrs.get("sip.from")
        if phone:
            return str(phone)
        if participant.identity.startswith("+"):
            return participant.identity
    return ""


def _extract_called_did(ctx: agents.JobContext) -> str:
    for participant in ctx.room.remote_participants.values():
        attrs = getattr(participant, "attributes", {}) or {}
        did = attrs.get("sip.trunkPhoneNumber") or attrs.get("sip.to")
        if did:
            return str(did)
    return ""


def _build_stt_keyterms(config) -> list[str]:
    terms: list[str] = [config.agency.name, config.agency.city]
    terms.extend(config.qualification.target_localities)
    terms.extend(item.name for item in config.inventory)
    return [t for t in dict.fromkeys(terms) if t]


def _parse_job_metadata(ctx: agents.JobContext) -> dict[str, Any]:
    raw = getattr(getattr(ctx, "job", None), "metadata", "") or ""
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def _publish_room_event(ctx: agents.JobContext, payload: dict[str, Any]) -> None:
    local = getattr(getattr(ctx, "room", None), "local_participant", None)
    if local is None:
        return
    try:
        encoded = json.dumps(payload).encode("utf-8")
        asyncio.create_task(local.publish_data(encoded, reliable=True))
    except Exception:
        logger.debug("Skipping DataChannel publish for room event", exc_info=True)


async def entrypoint(ctx: agents.JobContext) -> None:
    settings = get_settings()
    job_meta = _parse_job_metadata(ctx)

    storage = CallStorage(
        database_url=settings.database_url,
        sqlite_path=str(settings.sqlite_db_path),
    )
    billing = BillingStorage(
        database_url=settings.database_url,
        sqlite_path=str(settings.sqlite_db_path),
    )
    messaging = MessagingDispatcher(
        provider=settings.messaging_provider,
        twilio_account_sid=settings.twilio_account_sid,
        twilio_auth_token=settings.twilio_auth_token,
        twilio_whatsapp_from=settings.twilio_whatsapp_from,
        twilio_sms_from=settings.twilio_sms_from,
        gupshup_api_key=settings.gupshup_api_key,
        gupshup_app_name=settings.gupshup_app_name,
        gupshup_source_number=settings.gupshup_source_number,
    )

    await ctx.connect()
    await ctx.wait_for_participant()

    called_did = _extract_called_did(ctx) or settings.plivo_did_number or settings.exotel_did_number
    if job_meta.get("client_id"):
        config = load_client_config(str(job_meta["client_id"]), settings.client_configs_dir)
    else:
        config = resolve_client_by_did(
            called_did, settings.client_configs_dir, settings.active_client_id
        )

    requested_lang = job_meta.get("language")
    if isinstance(requested_lang, str) and requested_lang in {"en-IN", "te-IN", "hi-IN"}:
        config.voice_pipeline.tts_language = requested_lang

    calendar = CalendarService(
        credentials_file=config.integrations.google_credentials_file
        or settings.google_calendar_credentials_file,
        default_calendar_id=config.integrations.google_calendar_id
        or settings.google_calendar_default_id,
        timezone=config.agency.timezone,
    )

    caller_phone = _extract_caller_phone(ctx)
    call_record = storage.create_call_session(
        client_id=config.client_id,
        room_name=ctx.room.name,
        caller_number=caller_phone,
        called_did=called_did,
    )

    profile = config.voice_pipeline
    tts_inst = build_tts(profile, settings)
    vad_inst = ctx.proc.userdata.get("vad") or build_vad()

    state = CallContextState(
        call_session_id=call_record.id,
        caller_phone=caller_phone,
    )
    toolset = ReceptionistToolset(
        config=config,
        storage=storage,
        calendar=calendar,
        messaging=messaging,
        state=state,
        tts=tts_inst,
        billing=billing,
        app_env=settings.app_env,
        settings=settings,
    )

    session = AgentSession(
        stt=build_stt(profile, settings, keyterms=_build_stt_keyterms(config)),
        llm=build_llm(profile, settings),
        tts=tts_inst,
        vad=vad_inst,
        aec_warmup_duration=0.0,
        turn_handling={
            "endpointing": {"min_delay": 0.40, "max_delay": 1.2},
            "interruption": {
                "enabled": profile.allow_interruptions,
                "min_duration": profile.min_interruption_duration,
            },
            "preemptive_generation": {
                "enabled": False,
            },
        },
    )

    @session.on("conversation_item_added")
    def _on_conversation_item_added(event) -> None:
        item = getattr(event, "item", None)
        if item is None:
            return
        text = getattr(item, "text_content", None)
        if not text:
            return
        role = getattr(item, "role", "system")
        speaker = (
            "caller"
            if role == "user"
            else ("agent" if role == "assistant" else "system")
        )
        storage.append_transcript(
            call_session_id=call_record.id,
            speaker=speaker,
            content=text,
        )
        _publish_room_event(
            ctx,
            {
                "type": "transcript",
                "speaker": "user" if speaker == "caller" else speaker,
                "text": text,
            },
        )

    @session.on("function_tools_executed")
    def _on_tools_executed(event) -> None:
        zipped = getattr(event, "zipped", None)
        if not callable(zipped):
            return
        for fn_call, _fn_out in zipped():
            name = getattr(fn_call, "name", "tool")
            args = getattr(fn_call, "arguments", "")
            _publish_room_event(
                ctx,
                {
                    "type": "tool_call",
                    "name": name,
                    "arguments": args,
                },
            )

    @session.on("agent_state_changed")
    def _on_agent_state(event) -> None:
        state_val = getattr(event, "new_state", None)
        if state_val is not None:
            _publish_room_event(
                ctx,
                {"type": "agent_state", "state": str(state_val)},
            )

    @session.on("close")
    def _on_session_close(_event) -> None:
        duration_sec = storage.complete_call_session(call_record.id)
        try:
            billing.record_call_duration(
                client_id=config.client_id,
                call_session_id=call_record.id,
                duration_seconds=max(1, duration_sec),
            )
            from ireceptionist.api.billing_routes import maybe_dispatch_quota_alert

            asyncio.create_task(
                maybe_dispatch_quota_alert(config.client_id, settings, billing)
            )
        except Exception:
            logger.exception("Failed to record call usage for session %s", call_record.id)
        logger.info("Closed call session %s for room %s", call_record.id, ctx.room.name)

    agent = RealEstateReceptionistAgent(
        instructions=build_agent_instructions(config),
        tools=toolset.as_tools(),
    )

    await session.start(room=ctx.room, agent=agent)
    if billing.should_failover_inbound(config.client_id):
        await session.say(
            (
                f"Thank you for calling {config.agency.name}. "
                f"Let me connect you directly with our team coordinator {config.agency.failover_agent_name} "
                f"at {config.agency.failover_agent_phone} right away."
            ),
            allow_interruptions=True,
        )
        return
    await session.say(
        f"Hi, thanks for calling {config.agency.name}, this is Kavya. How can I help you today?",
        allow_interruptions=True,
    )


if __name__ == "__main__":
    agents.cli.run_app(
        agents.WorkerOptions(
            entrypoint_fnc=entrypoint,
            prewarm_fnc=prewarm,
            num_idle_processes=2,
        )
    )
