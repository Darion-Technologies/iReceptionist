"""LiveKit function tools for lead qualification, calendar booking, and notifications."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Literal
from uuid import uuid4
from zoneinfo import ZoneInfo

from livekit.agents import RunContext, function_tool

from ireceptionist.api.auth_routes import create_visit_manage_token
from ireceptionist.config.loader import format_inr_lakhs
from ireceptionist.config.schema import ClientConfig
from ireceptionist.integrations import CalendarService, CallStorage, MessagingDispatcher
from ireceptionist.integrations.billing_storage import BillingStorage
from ireceptionist.integrations.storage import QualificationStatus
from ireceptionist.settings import AppSettings


@dataclass
class CallContextState:
    """Mutable per-call state shared across tool invocations."""

    call_session_id: str | None = None
    caller_phone: str = ""
    caller_name: str = ""
    last_lead_id: str | None = None


def evaluate_qualification(
    *,
    config: ClientConfig,
    budget_max_inr: int | None,
    preferred_locations: list[str],
    acquisition_timeline: str,
) -> tuple[QualificationStatus, str]:
    """Deterministically score a lead against the client's qualification bounds."""
    reasons: list[str] = []
    min_budget = config.qualification.min_budget_inr

    if budget_max_inr is not None and budget_max_inr < min_budget:
        reasons.append(
            f"Budget {format_inr_lakhs(budget_max_inr)} is below threshold {format_inr_lakhs(min_budget)}."
        )
        return "unqualified", " ".join(reasons)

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

        @function_tool
        async def record_qualified_lead(
            ctx: RunContext,
            caller_name: str,
            caller_phone: str,
            budget_min_inr: int | None = None,
            budget_max_inr: int | None = None,
            preferred_locations: list[str] | None = None,
            asset_category: str = "",
            acquisition_timeline: str = "",
            notes: str = "",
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
            """
            locations = preferred_locations or []
            phone = caller_phone.strip() or state.caller_phone
            name = caller_name.strip() or state.caller_name or "Prospective Buyer"
            state.caller_name = name
            if phone:
                state.caller_phone = phone

            status, eval_reason = evaluate_qualification(
                config=config,
                budget_max_inr=budget_max_inr,
                preferred_locations=locations,
                acquisition_timeline=acquisition_timeline,
            )
            combined_notes = f"{eval_reason} {notes}".strip()

            lead = storage.save_lead(
                client_id=config.client_id,
                caller_name=name,
                caller_phone=phone,
                budget_min_inr=budget_min_inr,
                budget_max_inr=budget_max_inr,
                preferred_locations=locations,
                asset_category=asset_category,
                acquisition_timeline=acquisition_timeline,
                qualification_status=status,
                qualification_notes=combined_notes,
                call_session_id=state.call_session_id,
            )
            state.last_lead_id = lead.id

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

            slots = calendar.get_available_slots(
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

            for existing_b in storage.list_bookings(client_id=config.client_id):
                if existing_b.confirmation_status == "cancelled":
                    continue
                b_start = existing_b.scheduled_start.astimezone(tz)
                b_end = existing_b.scheduled_end.astimezone(tz)
                if b_start < end_dt and b_end > start_dt:
                    return json.dumps(
                        {"error": "Requested slot is already booked for this agency."}
                    )

            final_name = (
                prospect_name.strip() or state.caller_name or "Prospective Buyer"
            )
            final_phone = prospect_phone.strip() or state.caller_phone

            try:
                cal_result = calendar.book_site_visit(
                    project_name=project_name,
                    prospect_name=final_name,
                    prospect_phone=final_phone,
                    start_time=start_dt,
                    duration_minutes=config.integrations.visit_duration_minutes,
                    calendar_id=config.integrations.google_calendar_id,
                    notes=notes,
                )
            except ValueError as exc:
                return json.dumps({"error": str(exc)})

            visit_time_display = cal_result.start.strftime(
                "%d %b %Y, %I:%M %p"
            ).replace(" 0", " ")
            booking_id = str(uuid4())
            manage_url = ""
            if settings is not None and settings.public_base_url.strip():
                manage_token = create_visit_manage_token(booking_id, settings)
                base_url = settings.public_base_url.strip().rstrip("/")
                manage_url = f"{base_url}/visit/{booking_id}?token={manage_token}"
            report = await messaging.send_visit_confirmations(
                agency_name=config.agency.name,
                project_name=project_name,
                visit_time_display=visit_time_display,
                prospect_name=final_name,
                prospect_phone=final_phone,
                agent_name=config.agency.failover_agent_name,
                agent_phone=config.agency.failover_agent_phone,
                calendar_link=cal_result.html_link,
                manage_url=manage_url,
                webhook_url=config.integrations.notification_webhook_url,
                whatsapp_enabled=config.integrations.whatsapp_enabled,
                sms_enabled=config.integrations.sms_enabled,
            )

            booking = storage.save_booking(
                client_id=config.client_id,
                project_name=project_name,
                scheduled_start=cal_result.start,
                scheduled_end=cal_result.end,
                calendar_event_id=cal_result.event_id,
                lead_id=state.last_lead_id,
                call_session_id=state.call_session_id,
                whatsapp_dispatched=report.whatsapp_sent,
                sms_dispatched=report.sms_sent,
                booking_id=booking_id,
            )
            provider = getattr(messaging, "_provider", "dry_run")
            if billing is not None and not (provider == "dry_run" and app_env.lower() == "production"):
                if report.whatsapp_sent:
                    billing.record_usage_event(
                        client_id=config.client_id,
                        metric_type="whatsapp_msg",
                        quantity=1.0,
                        idempotency_key=f"notif:{booking.id}:whatsapp",
                        metadata={"booking_id": booking.id, "source": "voice_agent"},
                    )
                if report.sms_sent:
                    billing.record_usage_event(
                        client_id=config.client_id,
                        metric_type="sms_msg",
                        quantity=1.0,
                        idempotency_key=f"notif:{booking.id}:sms",
                        metadata={"booking_id": booking.id, "source": "voice_agent"},
                    )

            return json.dumps(
                {
                    "booking_id": booking.id,
                    "calendar_event_id": cal_result.event_id,
                    "project_name": project_name,
                    "visit_time": visit_time_display,
                    "whatsapp_dispatched": report.whatsapp_sent,
                    "sms_dispatched": report.sms_sent,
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

        tools: list[Any] = [
            record_qualified_lead,
            check_calendar_availability,
            book_site_visit,
            request_human_callback,
        ]

        if tts is not None and hasattr(tts, "update_options"):
            flash_speakers = {
                "en-IN": config.voice_pipeline.tts_voice or "simran_en_conversation",
                "te-IN": "kavitha_te_conversation",
                "hi-IN": "kavya_hi_conversational",
            }
            v3_speakers = {
                "en-IN": config.voice_pipeline.tts_voice or "priya",
                "te-IN": "kavitha",
                "hi-IN": "kavya",
            }

            @function_tool
            async def switch_language(
                ctx: RunContext,
                language_code: Literal["en-IN", "te-IN", "hi-IN"],
            ) -> str:
                """Switch the spoken voice language to English (en-IN), Telugu (te-IN), or Hindi (hi-IN).

                Args:
                    language_code: Target BCP-47 Indian language code ("en-IN", "te-IN", or "hi-IN").
                """
                opts = getattr(tts, "_opts", None)
                model_name = getattr(opts, "model", config.voice_pipeline.tts_model)
                speaker_map = (
                    flash_speakers if model_name == "bulbul:v4-flash" else v3_speakers
                )
                speaker = speaker_map[language_code]
                tts.update_options(
                    target_language_code=language_code,
                    speaker=speaker,
                )
                return json.dumps(
                    {
                        "language_code": language_code,
                        "speaker": speaker,
                    }
                )

            tools.append(switch_language)

        return tools
