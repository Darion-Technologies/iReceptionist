"""Booking, calendar availability, Google Calendar OAuth, and visit-management routes."""

from __future__ import annotations

import logging
import sys
from dataclasses import asdict
from datetime import date as date_type
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from ireceptionist.api.auth_routes import (
    SessionCtxDep,
    _require_client_admin,
    create_visit_manage_token,
    require_tenant_or_superadmin,
    require_visit_manage_access,
)
from ireceptionist.api.billing_routes import meter_booking_notifications
from ireceptionist.api.deps import (
    BillingStorageDep,
    SettingsDep,
    StorageDep,
    validate_client_config_security,
)
from ireceptionist.api.rate_limit import SlidingWindowRateLimiter, get_client_ip
from ireceptionist.config import (
    ClientConfig,
    ClientConfigNotFoundError,
    load_client_config,
    save_client_config,
)
from ireceptionist.integrations import (
    BookingConflictError,
    CalendarService,
    CallStorage,
    MessagingDispatcher,
    SimulatedCalendarError,
)
from ireceptionist.integrations.google_oauth import (
    build_google_auth_url,
    create_signed_state,
    exchange_code_for_credentials,
    generate_pkce_pair,
    is_google_oauth_configured,
    read_connected_google_email,
    save_client_oauth_credentials,
    verify_signed_state_with_pkce,
)
from ireceptionist.integrations.messaging import visit_reference
from ireceptionist.settings import AppSettings

router = APIRouter()
_LOGGER = logging.getLogger(__name__)
_FALLBACK_BOOKING_LIMITER = SlidingWindowRateLimiter()
_DEFAULT_EXCHANGE_CODE_FOR_CREDENTIALS = exchange_code_for_credentials


class BookingStatusPatch(BaseModel):
    confirmation_status: str | None = Field(
        default=None,
        pattern="^(confirmed|completed|cancelled|rescheduled)$",
    )
    scheduled_start: str | None = None
    project_name: str | None = Field(default=None, min_length=1, max_length=160)


class CalendarSyncUpdate(BaseModel):
    google_calendar_id: str = Field(min_length=1)
    google_credentials_file: str = ""
    visit_duration_minutes: int = Field(default=45, ge=15, le=180)
    slot_window_start_hour: int = Field(default=10, ge=0, le=23)
    slot_window_end_hour: int = Field(default=18, ge=1, le=23)


class ManualBookingRequest(BaseModel):
    client_id: str
    project_name: str
    prospect_name: str
    prospect_phone: str
    scheduled_start: str
    notes: str = ""


def _calendar_for_client(config: ClientConfig, settings: AppSettings) -> CalendarService:
    creds_file = (
        config.integrations.google_credentials_file or settings.google_calendar_credentials_file
    )
    return CalendarService(
        credentials_file=creds_file,
        default_calendar_id=config.integrations.google_calendar_id
        or settings.google_calendar_default_id,
        timezone=config.agency.timezone,
    )


def enrich_bookings(
    storage: CallStorage,
    client_id: str | None = None,
    *,
    calls: list[Any] | None = None,
    leads: list[Any] | None = None,
    bookings: list[Any] | None = None,
) -> list[dict[str, Any]]:
    if calls is None or leads is None or bookings is None:
        fetched_calls, fetched_leads, fetched_bookings = storage.list_dashboard_records(
            client_id=client_id
        )
        calls = fetched_calls if calls is None else calls
        leads = fetched_leads if leads is None else leads
        bookings = fetched_bookings if bookings is None else bookings
    leads_by_id = {lead.id: lead for lead in leads}
    sessions_by_id = {s.id: s for s in calls}
    enriched: list[dict[str, Any]] = []
    for booking in bookings:
        item = asdict(booking)
        item["visit_id"] = visit_reference(booking.id)
        lead = leads_by_id.get(booking.lead_id) if booking.lead_id else None
        session = (
            sessions_by_id.get(booking.call_session_id)
            if booking.call_session_id
            else None
        )
        item["prospect_name"] = (
            lead.caller_name if lead and lead.caller_name else "Walk-in / Prospect"
        )
        item["prospect_phone"] = (
            lead.caller_phone
            if lead and lead.caller_phone
            else (session.caller_number if session else "")
        )
        item["qualification_status"] = lead.qualification_status if lead else "qualified"
        item["notes"] = lead.qualification_notes if lead else ""
        item["calendar_link"] = (
            f"https://calendar.google.com/calendar/event?eid={booking.calendar_event_id}"
            if booking.calendar_event_id and not booking.calendar_event_id.startswith("dryrun-")
            else ""
        )
        enriched.append(item)
    return enriched


def _booking_limiter(request: Request) -> SlidingWindowRateLimiter:
    return getattr(request.app.state, "booking_rate_limiter", _FALLBACK_BOOKING_LIMITER)


def _check_visit_pin_rate_limit(
    request: Request, booking_id: str, settings: AppSettings
) -> None:
    allowed, retry_after = _booking_limiter(request).check(
        f"visit_pin:{booking_id}:{get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers)}",
        limit=8,
        window_seconds=300,
        database_url=settings.database_url,
    )
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Too many verification attempts. Please retry later.",
            headers={"Retry-After": str(retry_after)},
        )


def _google_redirect_uri(request: Request, settings: AppSettings) -> str:
    if settings.google_oauth_redirect_uri.strip():
        return settings.google_oauth_redirect_uri.strip()
    return str(request.url_for("google_oauth_callback"))


def _booking_prospect_phone(storage: CallStorage, lead_id: str | None) -> str:
    if not lead_id:
        return ""
    lead = storage.get_lead(lead_id)
    return lead.caller_phone if lead else ""


@router.get("/api/v1/bookings")
def list_bookings(
    settings: SettingsDep,
    storage: StorageDep,
    ctx: SessionCtxDep,
    client_id: str | None = Query(default=None),
    enriched: bool = Query(default=False),
) -> list[dict[str, Any]]:
    require_tenant_or_superadmin(client_id, settings, ctx)
    if enriched:
        return enrich_bookings(storage, client_id=client_id)
    return [asdict(booking) for booking in storage.list_bookings(client_id=client_id)]


@router.post("/api/v1/bookings", status_code=201)
async def create_manual_booking(
    request: Request,
    payload: ManualBookingRequest,
    settings: SettingsDep,
    storage: StorageDep,
    billing: BillingStorageDep,
) -> dict[str, Any]:
    allowed, retry_after = _booking_limiter(request).check(
        f"booking:{get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers)}",
        limit=settings.booking_rate_limit_per_min,
        window_seconds=60,
        database_url=settings.database_url,
    )
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Too many booking requests. Please retry in a minute.",
            headers={"Retry-After": str(retry_after)},
        )
    try:
        config = load_client_config(
            payload.client_id,
            settings.client_configs_dir,
            database_url=settings.database_url,
        )
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    try:
        start_dt = datetime.fromisoformat(payload.scheduled_start)
    except ValueError as exc:
        raise HTTPException(
            status_code=422, detail="Invalid scheduled_start ISO datetime."
        ) from exc

    if start_dt.tzinfo is None:
        start_dt = start_dt.replace(tzinfo=ZoneInfo(config.agency.timezone))

    calendar = _calendar_for_client(config, settings)
    cal_id = config.integrations.google_calendar_id or settings.google_calendar_default_id
    end_dt = start_dt + timedelta(minutes=config.integrations.visit_duration_minutes)

    booking_id = str(uuid4())
    lead = storage.save_lead(
        client_id=config.client_id,
        caller_name=payload.prospect_name,
        caller_phone=payload.prospect_phone,
        budget_min_inr=None,
        budget_max_inr=None,
        preferred_locations=[],
        asset_category="",
        acquisition_timeline="",
        qualification_status="qualified" if config.qualification.min_budget_inr == 0 else "nurture",
        qualification_notes=payload.notes or "Booked via portal",
    )
    try:
        booking = storage.reserve_booking(
            client_id=config.client_id,
            project_name=payload.project_name,
            scheduled_start=start_dt,
            scheduled_end=end_dt,
            calendar_event_id=booking_id.replace("-", "") if calendar.is_live else "",
            lead_id=lead.id,
            confirmation_status="synchronization_pending",
            booking_id=booking_id,
        )
    except BookingConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    is_prod = settings.app_env.lower() == "production"
    cal_event_id = booking.calendar_event_id
    cal_html_link = ""
    final_status = "confirmed"
    cal_start = start_dt
    try:
        cal_res = calendar.book_site_visit(
            project_name=payload.project_name,
            prospect_name=payload.prospect_name,
            prospect_phone=payload.prospect_phone,
            start_time=start_dt,
            duration_minutes=config.integrations.visit_duration_minutes,
            calendar_id=cal_id,
            notes=payload.notes,
            allow_dry_run=not is_prod,
            event_id=cal_event_id,
        )
        cal_event_id = cal_res.event_id
        cal_html_link = cal_res.html_link
        cal_start = cal_res.start
    except SimulatedCalendarError:
        final_status = "reconciliation_required"
    except ValueError as exc:
        storage.update_booking_status(booking.id, "cancelled")
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception:
        _LOGGER.warning("Calendar sync failed for booking %s", booking.id, exc_info=True)
        final_status = "reconciliation_required"

    storage.update_booking_details(
        booking.id,
        calendar_event_id=cal_event_id,
        confirmation_status=final_status,
    )

    messaging = MessagingDispatcher.from_settings(settings)
    visit_display = cal_start.strftime("%d %b %Y, %I:%M %p").replace(" 0", " ")
    manage_token = create_visit_manage_token(booking.id, settings)
    base_url = (
        settings.public_base_url.strip().rstrip("/")
        or str(request.base_url).rstrip("/")
    )
    manage_url = f"{base_url}/visit/{booking.id}?token={manage_token}"
    report = await messaging.send_visit_confirmations(
        agency_name=config.agency.name,
        project_name=payload.project_name,
        visit_time_display=visit_display,
        prospect_name=payload.prospect_name,
        prospect_phone=payload.prospect_phone,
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
    meter_booking_notifications(
        billing,
        client_id=config.client_id,
        booking_id=booking.id,
        whatsapp_count=report.whatsapp_count,
        sms_count=report.sms_count,
        provider=settings.messaging_provider,
        app_env=settings.app_env,
    )
    result = asdict(booking)
    result["manage_token"] = manage_token
    return result


@router.get("/api/v1/clients/{client_id}/slots")
def get_client_slots(
    client_id: str,
    settings: SettingsDep,
    storage: StorageDep,
    ctx: SessionCtxDep,
    date: str = Query(default=""),
) -> dict[str, Any]:
    can_see_booking_pii = (
        settings.auth_mode.lower() != "enforced"
        or (
            ctx.user is not None
            and (
                ctx.user.global_role == "superadmin"
                or any(m.client_id == client_id for m in ctx.memberships)
            )
        )
    )
    try:
        config = load_client_config(
            client_id, settings.client_configs_dir, database_url=settings.database_url
        )
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    tz = ZoneInfo(config.agency.timezone)
    if date:
        try:
            target_day = date_type.fromisoformat(date)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Invalid date (use YYYY-MM-DD).") from exc
    else:
        target_day = (datetime.now(tz) + timedelta(days=1)).date()

    calendar = _calendar_for_client(config, settings)
    cal_id = config.integrations.google_calendar_id or settings.google_calendar_default_id
    window_start = datetime.combine(
        target_day, time(hour=config.integrations.slot_window_start_hour, minute=0), tzinfo=tz
    )
    window_end = datetime.combine(
        target_day, time(hour=config.integrations.slot_window_end_hour, minute=0), tzinfo=tz
    )

    google_busy: list[tuple[datetime, datetime]] = []
    google_error = ""
    if calendar.is_live:
        try:
            google_busy = calendar.fetch_busy_intervals(
                calendar_id=cal_id, window_start=window_start, window_end=window_end
            )
        except Exception as exc:  # noqa: BLE001 - degrade gracefully to DB slots
            google_error = str(exc)

    db_bookings = enrich_bookings(storage, client_id=client_id)
    day_bookings: list[tuple[datetime, datetime, dict[str, Any]]] = []
    for b in db_bookings:
        if b["confirmation_status"] == "cancelled":
            continue
        b_start = datetime.fromisoformat(str(b["scheduled_start"])).astimezone(tz)
        b_end = datetime.fromisoformat(str(b["scheduled_end"])).astimezone(tz)
        if b_end > window_start and b_start < window_end:
            day_bookings.append((b_start, b_end, b))

    delta = timedelta(minutes=config.integrations.visit_duration_minutes)
    cursor = window_start
    slots: list[dict[str, Any]] = []
    while cursor + delta <= window_end:
        cand_end = cursor + delta
        db_hit = next(
            (item for b_s, b_e, item in day_bookings if b_s < cand_end and b_e > cursor),
            None,
        )
        g_hit = any(g_s < cand_end and g_e > cursor for g_s, g_e in google_busy)
        reason = "booked" if db_hit else ("google_busy" if g_hit else "available")
        slots.append(
            {
                "start_iso": cursor.isoformat(),
                "end_iso": cand_end.isoformat(),
                "time_hhmm": cursor.strftime("%H:%M"),
                "label": f"{cursor.strftime('%I:%M %p').lstrip('0')} – {cand_end.strftime('%I:%M %p').lstrip('0')}",
                "available": reason == "available",
                "reason": reason,
                "booking": db_hit if can_see_booking_pii else None,
            }
        )
        cursor += delta

    connected_email = read_connected_google_email(config.integrations.google_credentials_file)
    return {
        "client_id": config.client_id,
        "date": target_day.isoformat(),
        "timezone": config.agency.timezone,
        "visit_duration_minutes": config.integrations.visit_duration_minutes,
        "google_sync": {
            "connected": calendar.is_live and not google_error,
            "mode": "google_live" if (calendar.is_live and not google_error) else "local_calendar",
            "calendar_id": cal_id if can_see_booking_pii else "",
            "connected_email": (
                (connected_email or (cal_id if "@" in cal_id else "")) if can_see_booking_pii else ""
            ),
            "oauth_configured": is_google_oauth_configured(settings),
            "error": google_error if can_see_booking_pii else "",
        },
        "slots": slots,
    }


@router.put("/api/v1/clients/{client_id}/calendar-sync")
def update_client_calendar_sync(
    client_id: str,
    payload: CalendarSyncUpdate,
    settings: SettingsDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    if payload.slot_window_end_hour <= payload.slot_window_start_hour:
        raise HTTPException(
            status_code=422,
            detail="slot_window_end_hour must be greater than slot_window_start_hour.",
        )
    try:
        config = load_client_config(
            client_id, settings.client_configs_dir, database_url=settings.database_url
        )
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    updated = config.model_copy(
        update={
            "integrations": config.integrations.model_copy(
                update={
                    "google_calendar_id": payload.google_calendar_id.strip(),
                    "google_credentials_file": payload.google_credentials_file.strip(),
                    "visit_duration_minutes": payload.visit_duration_minutes,
                    "slot_window_start_hour": payload.slot_window_start_hour,
                    "slot_window_end_hour": payload.slot_window_end_hour,
                }
            )
        }
    )
    validate_client_config_security(client_id, updated, settings)
    save_client_config(
        updated, settings.client_configs_dir, database_url=settings.database_url
    )
    calendar = _calendar_for_client(updated, settings)
    return {
        "client_id": updated.client_id,
        "google_calendar_id": updated.integrations.google_calendar_id,
        "connected": calendar.is_live,
        "integrations": updated.integrations.model_dump(),
    }


@router.get("/api/v1/clients/{client_id}/google-oauth/start", response_model=None)
def start_google_oauth(
    client_id: str,
    request: Request,
    settings: SettingsDep,
    ctx: SessionCtxDep,
    mode: str = Query(default="redirect"),
    return_to: str = Query(default=""),
) -> dict[str, Any] | RedirectResponse:
    _require_client_admin(client_id, settings, ctx)
    try:
        config = load_client_config(
            client_id, settings.client_configs_dir, database_url=settings.database_url
        )
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    safe_return = (
        return_to
        if return_to.startswith("/") and not return_to.startswith("//")
        else f"/client/{client_id}"
    )
    if not is_google_oauth_configured(settings):
        if mode == "json":
            return {
                "oauth_configured": False,
                "auth_url": None,
                "detail": "Google Sign-In is not configured on this server yet. Add GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET in .env to enable one-click connect.",
            }
        qs = urlencode({"google_error": "Google Sign-In is not configured yet in server .env"})
        return RedirectResponse(url=f"{safe_return}?{qs}", status_code=302)

    redirect_uri = _google_redirect_uri(request, settings)
    code_verifier, code_challenge = generate_pkce_pair()
    state = create_signed_state(
        client_id=client_id,
        return_to=safe_return,
        settings=settings,
        pkce_verifier=code_verifier,
    )
    hint = (
        config.integrations.google_calendar_id
        if "@" in config.integrations.google_calendar_id
        else ""
    )
    auth_url = build_google_auth_url(
        client_id=settings.google_oauth_client_id.strip(),
        redirect_uri=redirect_uri,
        state=state,
        login_hint=hint,
        code_challenge=code_challenge,
    )
    if mode == "json":
        return {"oauth_configured": True, "auth_url": auth_url}
    return RedirectResponse(url=auth_url, status_code=302)


@router.get("/api/v1/integrations/google/callback", name="google_oauth_callback")
async def google_oauth_callback(
    request: Request,
    settings: SettingsDep,
    code: str = Query(default=""),
    state: str = Query(default=""),
    error: str = Query(default=""),
) -> RedirectResponse:
    fallback_path = f"/client/{settings.active_client_id}"
    if error:
        qs = urlencode({"google_error": f"Google sign-in was cancelled or denied ({error})."})
        return RedirectResponse(url=f"{fallback_path}?{qs}", status_code=302)
    if not code or not state:
        qs = urlencode({"google_error": "Missing authorization code from Google."})
        return RedirectResponse(url=f"{fallback_path}?{qs}", status_code=302)

    try:
        client_id, return_to, pkce_verifier = verify_signed_state_with_pkce(state, settings)
        config = load_client_config(
            client_id, settings.client_configs_dir, database_url=settings.database_url
        )
    except Exception:  # noqa: BLE001 - redirect malformed OAuth state to UI
        qs = urlencode({"google_error": "Google OAuth state verification failed. Please retry."})
        return RedirectResponse(url=f"{fallback_path}?{qs}", status_code=302)

    try:
        redirect_uri = _google_redirect_uri(request, settings)
        app_mod = sys.modules.get("ireceptionist.api.app")
        app_exchange = getattr(app_mod, "exchange_code_for_credentials", None) if app_mod else None
        exchange_fn = (
            app_exchange
            if app_exchange is not None and app_exchange is not _DEFAULT_EXCHANGE_CODE_FOR_CREDENTIALS
            else exchange_code_for_credentials
        )
        creds_payload, connected_email = await exchange_fn(
            code=code,
            redirect_uri=redirect_uri,
            settings=settings,
            code_verifier=pkce_verifier,
        )
        token_path = save_client_oauth_credentials(
            settings.google_tokens_dir, client_id, creds_payload
        )
        updated = config.model_copy(
            update={
                "integrations": config.integrations.model_copy(
                    update={
                        "google_credentials_file": str(token_path),
                        "google_calendar_id": (
                            connected_email
                            if "@" in connected_email
                            else (config.integrations.google_calendar_id or "primary")
                        ),
                    }
                )
            }
        )
        save_client_config(
            updated, settings.client_configs_dir, database_url=settings.database_url
        )
    except Exception as exc:  # noqa: BLE001 - surface token exchange failures cleanly
        qs = urlencode({"google_error": f"Could not complete Google Calendar sync: {exc}"})
        return RedirectResponse(url=f"{return_to}?{qs}", status_code=302)

    qs = urlencode({"google_connected": "1", "google_email": connected_email})
    return RedirectResponse(url=f"{return_to}?{qs}", status_code=302)


@router.post("/api/v1/clients/{client_id}/google-oauth/disconnect")
def disconnect_google_oauth(
    client_id: str,
    settings: SettingsDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    try:
        config = load_client_config(
            client_id, settings.client_configs_dir, database_url=settings.database_url
        )
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    creds_file = config.integrations.google_credentials_file
    if creds_file:
        try:
            resolved = Path(creds_file).resolve()
            tokens_root = settings.google_tokens_dir.resolve()
            if resolved.is_file() and (tokens_root in resolved.parents or resolved.parent == tokens_root):
                resolved.unlink(missing_ok=True)
        except OSError:
            pass

    updated = config.model_copy(
        update={
            "integrations": config.integrations.model_copy(
                update={
                    "google_credentials_file": "",
                    "google_calendar_id": "primary",
                }
            )
        }
    )
    save_client_config(
        updated, settings.client_configs_dir, database_url=settings.database_url
    )
    return {
        "client_id": updated.client_id,
        "connected": False,
        "google_calendar_id": "primary",
    }


@router.get("/api/v1/bookings/{booking_id}")
def get_single_booking(
    booking_id: str,
    request: Request,
    settings: SettingsDep,
    storage: StorageDep,
    ctx: SessionCtxDep,
    token: str = Query(default=""),
    phone_last4: str = Query(default=""),
) -> dict[str, Any]:
    if phone_last4:
        _check_visit_pin_rate_limit(request, booking_id, settings)
    booking = storage.get_booking(booking_id)
    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found.")
    require_visit_manage_access(
        booking_id=booking.id,
        client_id=booking.client_id,
        prospect_phone=_booking_prospect_phone(storage, booking.lead_id),
        manage_token=token,
        phone_last4=phone_last4,
        settings=settings,
        ctx=ctx,
    )
    enriched = next(
        (b for b in enrich_bookings(storage, client_id=booking.client_id) if b["id"] == booking_id),
        asdict(booking),
    )
    try:
        cfg = load_client_config(
            booking.client_id, settings.client_configs_dir, database_url=settings.database_url
        )
        agency_info = cfg.agency.model_dump()
        duration = cfg.integrations.visit_duration_minutes
    except ClientConfigNotFoundError:
        agency_info = {}
        duration = 45
    return {
        "booking": enriched,
        "agency": agency_info,
        "visit_duration_minutes": duration,
    }


@router.patch("/api/v1/bookings/{booking_id}")
def patch_booking(
    booking_id: str,
    request: Request,
    payload: BookingStatusPatch,
    settings: SettingsDep,
    storage: StorageDep,
    ctx: SessionCtxDep,
    token: str = Query(default=""),
    phone_last4: str = Query(default=""),
) -> dict[str, Any]:
    if phone_last4:
        _check_visit_pin_rate_limit(request, booking_id, settings)
    existing = storage.get_booking(booking_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Booking not found.")
    if (
        settings.auth_mode.lower() == "enforced"
        and ctx.user is not None
        and ctx.user.global_role != "superadmin"
    ):
        role = next((m.role for m in ctx.memberships if m.client_id == existing.client_id), None)
        if role == "viewer":
            raise HTTPException(
                status_code=403,
                detail="Viewers have read-only access to bookings.",
            )
    require_visit_manage_access(
        booking_id=existing.id,
        client_id=existing.client_id,
        prospect_phone=_booking_prospect_phone(storage, existing.lead_id),
        manage_token=token,
        phone_last4=phone_last4,
        settings=settings,
        ctx=ctx,
    )

    if payload.scheduled_start and payload.confirmation_status == "cancelled":
        raise HTTPException(status_code=422, detail="Cancel and reschedule are separate operations.")

    try:
        cfg = load_client_config(
            existing.client_id, settings.client_configs_dir, database_url=settings.database_url
        )
        calendar = _calendar_for_client(cfg, settings)
        cal_id = cfg.integrations.google_calendar_id or settings.google_calendar_default_id
        tz = ZoneInfo(cfg.agency.timezone)
        duration = cfg.integrations.visit_duration_minutes
    except ClientConfigNotFoundError:
        calendar = None
        cal_id = "primary"
        tz = ZoneInfo("Asia/Kolkata")
        duration = 45

    if payload.scheduled_start:
        try:
            new_start = datetime.fromisoformat(payload.scheduled_start)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Invalid scheduled_start ISO datetime.") from exc
        if new_start.tzinfo is None:
            new_start = new_start.replace(tzinfo=tz)
        new_end = new_start + timedelta(minutes=duration)

        if existing.calendar_event_id and calendar is None:
            raise HTTPException(status_code=503, detail="Calendar unavailable.")
        try:
            updated = storage.reschedule_booking(
                booking_id,
                new_start,
                new_end,
                confirmation_status=payload.confirmation_status or existing.confirmation_status,
                calendar=calendar,
                calendar_id=cal_id,
            )
        except BookingConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if updated is None:
            raise HTTPException(status_code=404, detail="Booking not found.")
        if payload.project_name:
            updated = storage.update_booking_fields(booking_id, project_name=payload.project_name) or updated
        return asdict(updated)

    if payload.confirmation_status == "cancelled":
        _cancel_calendar_event(calendar, existing.calendar_event_id, cal_id)

    updated = storage.update_booking_fields(
        booking_id,
        project_name=payload.project_name,
        confirmation_status=payload.confirmation_status,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Booking not found.")
    return asdict(updated)


def _cancel_calendar_event(calendar: CalendarService | None, event_id: str, calendar_id: str) -> None:
    if not event_id or event_id.startswith("dryrun-"):
        return
    if calendar is None:
        raise HTTPException(status_code=503, detail="Calendar unavailable.")
    try:
        calendar.cancel_event(event_id=event_id, calendar_id=calendar_id)
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Calendar cancellation could not be verified.") from exc


@router.delete("/api/v1/bookings/{booking_id}")
def delete_booking(
    booking_id: str,
    settings: SettingsDep,
    storage: StorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    existing = storage.get_booking(booking_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Booking not found.")
    _require_client_admin(existing.client_id, settings, ctx)
    try:
        cfg = load_client_config(
            existing.client_id, settings.client_configs_dir, database_url=settings.database_url
        )
        cal = _calendar_for_client(cfg, settings)
        cal_id = cfg.integrations.google_calendar_id or settings.google_calendar_default_id
    except ClientConfigNotFoundError:
        cal, cal_id = None, ""
    _cancel_calendar_event(cal, existing.calendar_event_id, cal_id)
    storage.delete_booking(booking_id)
    return {"deleted": True, "booking_id": booking_id}
