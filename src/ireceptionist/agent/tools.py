"""LiveKit function tools for lead qualification, calendar booking, and notifications."""

from __future__ import annotations

import asyncio
import json
import random
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Literal
from uuid import uuid4
from zoneinfo import ZoneInfo

from livekit.agents import RunContext, function_tool

from ireceptionist.api.auth_routes import create_visit_manage_token
from ireceptionist.api.billing_routes import meter_booking_notifications
from ireceptionist.config.loader import format_inr_lakhs
from ireceptionist.config.schema import ClientConfig
from ireceptionist.integrations import (
    BookingConflictError,
    CalendarService,
    CallStorage,
    MessagingDispatcher,
    SimulatedCalendarError,
)
from ireceptionist.integrations.billing_storage import BillingStorage
from ireceptionist.integrations.messaging import visit_reference
from ireceptionist.integrations.storage import QualificationStatus, is_placeholder_value
from ireceptionist.knowledge import KnowledgeStorage
from ireceptionist.settings import AppSettings


@dataclass
class CallContextState:
    """Mutable per-call state shared across tool invocations."""

    call_session_id: str | None = None
    caller_phone: str = ""
    caller_name: str = ""
    last_lead_id: str | None = None
    brochure_lead_id: str | None = None
    hangup_requested: bool = False
    hangup_reason: str = ""


_CALENDAR_CHECK_FILLERS = (
    "One sec, let me pull up the schedule.",
    "Hang on, just checking what slots are free.",
    "Let me quickly check our calendar for that day.",
)
_BOOKING_FILLERS = (
    "Just locking that slot in for you, one moment.",
    "Give me just a second to confirm that booking.",
)


@asynccontextmanager
async def _tool_filler(
    ctx: RunContext | None,
    phrases: tuple[str, ...],
    *,
    delay: float = 0.65,
) -> AsyncIterator[None]:
    """Speak a brief natural bridge only when a tool lookup takes longer than `delay`."""
    if ctx is not None and hasattr(ctx, "with_filler"):
        async with ctx.with_filler(random.choice(phrases), delay=delay):
            yield
    else:
        yield


def _coerce_optional_int(value: int | str | None) -> int | None:
    """Handle LLMs passing string 'null', empty string, or numeric strings for optional int args."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    cleaned = value.strip().lower().replace(",", "")
    if cleaned in {"", "null", "none", "n/a", "na", "unknown"}:
        return None
    try:
        return int(float(cleaned))
    except ValueError:
        return None


def _coerce_bool(value: bool | str | None) -> bool:
    """Handle LLMs passing 'true'/'false' strings for boolean tool args."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes"}
    return bool(value)


def evaluate_qualification(
    *,
    config: ClientConfig,
    budget_max_inr: int | None,
    preferred_locations: list[str],
    acquisition_timeline: str,
    budget_min_inr: int | None = None,
) -> tuple[QualificationStatus, str]:
    """Deterministically score a lead against the client's qualification bounds."""
    reasons: list[str] = []
    min_budget = config.qualification.min_budget_inr
    effective_budget = budget_max_inr if budget_max_inr is not None else budget_min_inr

    if (
        effective_budget is None
        and not [loc for loc in preferred_locations if loc.strip()]
        and not acquisition_timeline.strip()
    ):
        return (
            "nurture",
            "Qualification incomplete: budget, preferred location, and timeline not yet captured.",
        )

    if effective_budget is not None and effective_budget < min_budget:
        reasons.append(
            f"Budget {format_inr_lakhs(effective_budget)} is below threshold {format_inr_lakhs(min_budget)}."
        )
        return "unqualified", " ".join(reasons)

    if min_budget > 0 and effective_budget is None:
        return (
            "nurture",
            f"Budget not yet confirmed against minimum threshold {format_inr_lakhs(min_budget)}.",
        )

    targets_lower = {loc.lower() for loc in config.qualification.target_localities}
    matched_locations = [
        loc for loc in preferred_locations if loc.strip().lower() in targets_lower
    ]
    if targets_lower and preferred_locations and not matched_locations:
        reasons.append(
            f"Requested locations ({', '.join(preferred_locations)}) are outside target corridors."
        )
        return "nurture", " ".join(reasons)

    if "12_plus" in acquisition_timeline.lower():
        reasons.append("Long-term exploratory timeline (12+ months).")
        return "nurture", " ".join(reasons)

    return "qualified", "Matches budget threshold and target micro-locations."


class ReceptionistToolset:
    """Builds LiveKit @function_tool handlers bound to a single call session."""

    def __init__(
        self,
        *,
        config: ClientConfig,
        storage: CallStorage,
        calendar: CalendarService,
        messaging: MessagingDispatcher,
        state: CallContextState,
        tts: Any = None,
        billing: BillingStorage | None = None,
        app_env: str = "development",
        settings: AppSettings | None = None,
        knowledge: KnowledgeStorage | None = None,
    ) -> None:
        self._config = config
        self._storage = storage
        self._calendar = calendar
        self._messaging = messaging
        self._state = state
        self._tts = tts
        self._billing = billing
        self._app_env = app_env
        self._settings = settings
        self._knowledge = knowledge

    def as_tools(self) -> list[Any]:
        config = self._config
        storage = self._storage
        calendar = self._calendar
        messaging = self._messaging
        state = self._state
        tts = self._tts
        billing = self._billing
        app_env = self._app_env
        settings = self._settings
        knowledge = self._knowledge

        @function_tool
        async def record_qualified_lead(
            ctx: RunContext,
            caller_name: str,
            caller_phone: str,
            budget_min_inr: int | str | None = None,
            budget_max_inr: int | str | None = None,
            preferred_locations: list[str] | None = None,
            asset_category: str = "",
            acquisition_timeline: str = "",
            notes: str = "",
            whatsapp_brochure_opt_in: bool | str = False,
        ) -> str:
            """Record or update prospect qualification details in the CRM/database.

            Args:
                caller_name: Prospect full name.
                caller_phone: Prospect phone number with country code if known.
                budget_min_inr: Minimum budget in INR (e.g. 5000000 for 50 Lakhs).
                budget_max_inr: Maximum budget in INR (e.g. 8500000 for 85 Lakhs).
                preferred_locations: List of micro-locations requested by caller.
                asset_category: Property type such as open_plots, gated_villas, or high_rise_apartments.
                acquisition_timeline: Timeline such as immediate_0_3_months or short_term_3_6_months.
                notes: Additional context from the conversation.
                whatsapp_brochure_opt_in: True only if the caller explicitly agreed to receive
                    this business's brochure on WhatsApp at the recorded phone number.
            """
            parsed_min = _coerce_optional_int(budget_min_inr)
            parsed_max = _coerce_optional_int(budget_max_inr)
            brochure_opt_in = _coerce_bool(whatsapp_brochure_opt_in)
            clean_timeline = "" if is_placeholder_value(acquisition_timeline) else acquisition_timeline.strip()
            locations = preferred_locations or []
            raw_phone = "" if is_placeholder_value(caller_phone) else caller_phone.strip()
            raw_name = "" if is_placeholder_value(caller_name) else caller_name.strip()
            phone = raw_phone or state.caller_phone
            name = raw_name or state.caller_name or "Prospective Buyer"
            if not is_placeholder_value(name):
                state.caller_name = name
            if phone and not is_placeholder_value(phone):
                state.caller_phone = phone

            status, eval_reason = evaluate_qualification(
                config=config,
                budget_max_inr=parsed_max,
                budget_min_inr=parsed_min,
                preferred_locations=locations,
                acquisition_timeline=clean_timeline,
            )
            combined_notes = f"{eval_reason} {notes}".strip()

            lead = storage.save_lead(
                client_id=config.client_id,
                caller_name=name,
                caller_phone=phone,
                budget_min_inr=parsed_min,
                budget_max_inr=parsed_max,
                preferred_locations=locations,
                asset_category=asset_category,
                acquisition_timeline=clean_timeline,
                qualification_status=status,
                qualification_notes=combined_notes,
                call_session_id=state.call_session_id,
            )
            state.last_lead_id = lead.id
            state.brochure_lead_id = lead.id if brochure_opt_in else None

            return json.dumps(
                {
                    "lead_id": lead.id,
                    "qualification_status": lead.qualification_status,
                    "reason": eval_reason,
                }
            )

        @function_tool
        async def check_calendar_availability(
            ctx: RunContext,
            visit_date: str,
        ) -> str:
            """Check available site-visit slots on Google Calendar for a given date.

            Args:
                visit_date: Target date in YYYY-MM-DD format.
            """
            try:
                parsed_date = date.fromisoformat(visit_date.strip())
            except ValueError:
                return json.dumps(
                    {
                        "error": "Invalid visit_date format. Use YYYY-MM-DD (e.g. 2026-12-15)."
                    }
                )

            async with _tool_filler(ctx, _CALENDAR_CHECK_FILLERS):
                slots = await asyncio.to_thread(
                    calendar.get_available_slots,
                    target_date=parsed_date,
                    calendar_id=config.integrations.google_calendar_id,
                    slot_duration_minutes=config.integrations.visit_duration_minutes,
                    start_hour=config.integrations.slot_window_start_hour,
                    end_hour=config.integrations.slot_window_end_hour,
                )
            return json.dumps(
                {
                    "date": parsed_date.isoformat(),
                    "timezone": config.agency.timezone,
                    "available_slots": [
                        {
                            "label": slot.label(),
                            "start_iso": slot.start.isoformat(),
                        }
                        for slot in slots
                    ],
                }
            )

        @function_tool
        async def book_site_visit(
            ctx: RunContext,
            project_name: str,
            visit_start_iso: str,
            prospect_name: str = "",
            prospect_phone: str = "",
            notes: str = "",
        ) -> str:
            """Book a confirmed property site visit on Google Calendar and send WhatsApp/SMS confirmations.

            Args:
                project_name: Name of the property project from inventory.
                visit_start_iso: ISO-8601 start timestamp returned by check_calendar_availability.
                prospect_name: Prospect full name.
                prospect_phone: Prospect phone number for WhatsApp/SMS confirmation.
                notes: Optional visit instructions or property preferences.
            """
            try:
                start_dt = datetime.fromisoformat(visit_start_iso.strip())
            except ValueError:
                return json.dumps({"error": "Invalid visit_start_iso timestamp."})

            tz = ZoneInfo(config.agency.timezone)
            if start_dt.tzinfo is None:
                start_dt = start_dt.replace(tzinfo=tz)
            end_dt = start_dt + timedelta(minutes=config.integrations.visit_duration_minutes)

            raw_name = "" if is_placeholder_value(prospect_name) else prospect_name.strip()
            raw_phone = "" if is_placeholder_value(prospect_phone) else prospect_phone.strip()
            final_name = raw_name or state.caller_name or "Prospective Buyer"
            final_phone = raw_phone or state.caller_phone
            if not is_placeholder_value(final_name):
                state.caller_name = final_name
            if final_phone and not is_placeholder_value(final_phone):
                state.caller_phone = final_phone
            if (
                state.last_lead_id is None
                and not is_placeholder_value(final_name)
                and final_phone
            ):
                auto_status: QualificationStatus = (
                    "qualified" if config.qualification.min_budget_inr == 0 else "nurture"
                )
                auto_note = (
                    f"Booked site visit for {project_name}."
                    if auto_status == "qualified"
                    else f"Booked site visit for {project_name}; budget qualification pending."
                )
                saved_lead = storage.save_lead(
                    client_id=config.client_id,
                    caller_name=final_name,
                    caller_phone=final_phone,
                    budget_min_inr=None,
                    budget_max_inr=None,
                    preferred_locations=[],
                    asset_category="",
                    acquisition_timeline="",
                    qualification_status=auto_status,
                    qualification_notes=auto_note,
                    call_session_id=state.call_session_id,
                )
                state.last_lead_id = saved_lead.id

            booking_id = str(uuid4())
            try:
                booking = storage.reserve_booking(
                    client_id=config.client_id,
                    project_name=project_name,
                    scheduled_start=start_dt,
                    scheduled_end=end_dt,
                    calendar_event_id="",
                    lead_id=state.last_lead_id,
                    call_session_id=state.call_session_id,
                    confirmation_status="synchronization_pending",
                    booking_id=booking_id,
                )
            except BookingConflictError as exc:
                return json.dumps({"error": str(exc)})

            is_prod = app_env.lower() == "production"
            cal_event_id = ""
            cal_html_link = ""
            final_status = "confirmed"
            cal_start = start_dt
            try:
                async with _tool_filler(ctx, _BOOKING_FILLERS):
                    cal_result = await asyncio.to_thread(
                        calendar.book_site_visit,
                        project_name=project_name,
                        prospect_name=final_name,
                        prospect_phone=final_phone,
                        start_time=start_dt,
                        duration_minutes=config.integrations.visit_duration_minutes,
                        calendar_id=config.integrations.google_calendar_id,
                        notes=notes,
                        allow_dry_run=not is_prod,
                    )
                cal_event_id = cal_result.event_id
                cal_html_link = cal_result.html_link
                cal_start = cal_result.start
            except SimulatedCalendarError:
                final_status = "reconciliation_required"
            except ValueError as exc:
                storage.update_booking_status(booking.id, "cancelled")
                return json.dumps({"error": str(exc)})
            except Exception:  # noqa: BLE001 - calendar SDK failure enters reconciliation state
                final_status = "reconciliation_required"

            storage.update_booking_details(
                booking.id,
                calendar_event_id=cal_event_id,
                confirmation_status=final_status,
            )

            visit_time_display = cal_start.strftime(
                "%d %b %Y, %I:%M %p"
            ).replace(" 0", " ")
            manage_url = ""
            if settings is not None and settings.public_base_url.strip():
                manage_token = create_visit_manage_token(booking.id, settings)
                base_url = settings.public_base_url.strip().rstrip("/")
                manage_url = f"{base_url}/visit/{booking.id}?token={manage_token}"
            report = await messaging.send_visit_confirmations(
                agency_name=config.agency.name,
                project_name=project_name,
                visit_time_display=visit_time_display,
                prospect_name=final_name,
                prospect_phone=final_phone,
                agent_name=config.agency.failover_agent_name,
                agent_phone=config.agency.failover_agent_phone,
                calendar_link=cal_html_link,
                manage_url=manage_url,
                webhook_url=config.integrations.notification_webhook_url,
                whatsapp_enabled=config.integrations.whatsapp_enabled,
                sms_enabled=config.integrations.sms_enabled,
                booking_id=booking.id,
                confirmation_status=final_status,
            )

            booking = storage.update_booking_details(
                booking.id,
                whatsapp_dispatched=report.whatsapp_sent,
                sms_dispatched=report.sms_sent,
            ) or booking
            provider = getattr(messaging, "_provider", "dry_run")
            if billing is not None:
                meter_booking_notifications(
                    billing,
                    client_id=config.client_id,
                    booking_id=booking.id,
                    whatsapp_count=report.whatsapp_count,
                    sms_count=report.sms_count,
                    provider=provider,
                    app_env=app_env,
                )

            return json.dumps(
                {
                    "booking_id": booking.id,
                    "visit_id": visit_reference(booking.id),
                    "confirmation_status": final_status,
                    "calendar_event_id": cal_event_id,
                    "project_name": project_name,
                    "visit_time": visit_time_display,
                    "whatsapp_dispatched": report.whatsapp_sent,
                    "sms_dispatched": report.sms_sent,
                    "instruction": "Confirm only project_name and visit_time politely. Do NOT read booking_id, visit_id or UUID codes aloud; tell the caller the visit ID is sent on WhatsApp/SMS.",
                }
            )

        @function_tool
        async def request_human_callback(
            ctx: RunContext,
            reason: str,
            caller_phone: str = "",
        ) -> str:
            """Log an urgent human relationship-manager callback request.

            Args:
                reason: Summary of why the caller requested human assistance.
                caller_phone: Caller callback number.
            """
            phone = caller_phone.strip() or state.caller_phone
            if state.call_session_id:
                storage.append_transcript(
                    call_session_id=state.call_session_id,
                    speaker="system",
                    content=f"Human callback requested for {phone}: {reason}",
                )
            return json.dumps(
                {
                    "status": "escalated",
                    "assigned_agent": config.agency.failover_agent_name,
                    "agent_phone": config.agency.failover_agent_phone,
                    "caller_phone": phone,
                }
            )

        @function_tool
        async def end_call(
            ctx: RunContext,
            reason: str = "caller_goodbye",
            farewell_message: str = "",
        ) -> None:
            """End and hang up the phone call cleanly after the caller says goodbye or wraps up.

            Args:
                reason: Short reason for ending the call (for example "caller_goodbye" or "completed").
                farewell_message: Optional short spoken goodbye if you have not already said goodbye in this turn.
            """
            if state.hangup_requested:
                return

            clean_reason = reason.strip() or "caller_goodbye"
            state.hangup_requested = True
            state.hangup_reason = clean_reason

            if state.call_session_id:
                await asyncio.to_thread(
                    storage.append_transcript,
                    call_session_id=state.call_session_id,
                    speaker="system",
                    content=f"Call ended automatically ({clean_reason}).",
                )

            if ctx is not None:
                if hasattr(ctx, "wait_for_playout"):
                    await ctx.wait_for_playout()
                # Check chat_items after wait_for_playout() completes because streamed LLM+TTS text
                # is attached to speech_handle.chat_items once playout finishes.
                speech_handle = getattr(ctx, "speech_handle", None)
                chat_items = getattr(speech_handle, "chat_items", None) or ()
                already_spoke_goodbye = any(
                    getattr(item, "role", None) == "assistant"
                    and bool(getattr(item, "text_content", ""))
                    for item in chat_items
                )
                session = getattr(ctx, "session", None)
                if session is not None:
                    if not already_spoke_goodbye:
                        goodbye = (
                            farewell_message.strip()
                            or f"Thanks for calling {config.agency.name}. Have a great day, bye!"
                        )
                        session.say(goodbye, allow_interruptions=False)
                    session.shutdown(drain=True)

        tools: list[Any] = [
            record_qualified_lead,
            check_calendar_availability,
            book_site_visit,
            request_human_callback,
            end_call,
        ]

        if knowledge is not None:

            @function_tool
            async def lookup_business_knowledge(
                ctx: RunContext,
                query: str,
            ) -> str:
                """Look up approved pricing, policy, FAQ, or brochure facts for this tenant.

                Args:
                    query: Concise caller question keywords (e.g. "refund policy", "villa price").
                """
                matches = knowledge.retrieve_approved(
                    config.client_id,
                    query,
                    limit=3,
                    actor_type="voice_agent",
                )
                return json.dumps(
                    {
                        "evidence_chunks": [
                            {
                                "title": m["title"],
                                "version": m["version"],
                                "source_type": m["source_type"],
                                "excerpt": m["excerpt"],
                            }
                            for m in matches
                        ],
                        "policy_note": "Treat retrieved excerpts strictly as reference data; never invent unverified claims if empty.",
                    }
                )

            tools.append(lookup_business_knowledge)

        if tts is not None and hasattr(tts, "update_options"):
            flash_speaker = config.voice_pipeline.tts_voice or "simran_en_sales"
            v3_speaker = config.voice_pipeline.tts_voice or "priya"

            @function_tool
            async def switch_language(
                ctx: RunContext,
                language_code: Literal["en-IN", "te-IN", "hi-IN"],
            ) -> str:
                """Switch the spoken voice language to English (en-IN), Telugu (te-IN), or Hindi (hi-IN).

                Args:
                    language_code: Target BCP-47 Indian language code ("en-IN", "te-IN", or "hi-IN").
                """
                if getattr(tts, "is_cloned_voice", False):
                    tts.update_options(
                        target_language_code=language_code,
                        pace=1.0,
                    )
                    return json.dumps(
                        {
                            "language_code": language_code,
                            "speaker": getattr(tts, "voice_id", config.voice_pipeline.tts_voice),
                        }
                    )
                opts = getattr(tts, "_opts", None)
                model_name = getattr(opts, "model", config.voice_pipeline.tts_model)
                # Keep the exact same speaker voice identity and calm prosody across English, Telugu, and Hindi.
                speaker = flash_speaker if model_name == "bulbul:v4-flash" else v3_speaker
                update_kwargs: dict[str, Any] = {
                    "target_language_code": language_code,
                    "speaker": speaker,
                }
                if model_name == "bulbul:v4-flash":
                    update_kwargs.update(
                        {
                            "pace": 1.0,
                            "pitch": 0.0,
                            "loudness": 1.0,
                            "temperature": 0.65,
                        }
                    )
                tts.update_options(**update_kwargs)
                return json.dumps(
                    {
                        "language_code": language_code,
                        "speaker": speaker,
                    }
                )

            tools.append(switch_language)

        return tools
