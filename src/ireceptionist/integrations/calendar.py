"""Google Calendar availability checking and site-visit booking integration."""

from __future__ import annotations

import json
import threading
import time as _time
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from google.auth.transport.requests import Request
from google.oauth2 import credentials as oauth_credentials
from google.oauth2 import service_account
from googleapiclient.discovery import build

CALENDAR_SCOPES = ["https://www.googleapis.com/auth/calendar"]
_BUSY_CACHE_TTL = 20.0
_BUSY_CACHE_LOCK = threading.Lock()
_BUSY_CACHE: dict[tuple[str, str, str, str], tuple[float, list[tuple[datetime, datetime]]]] = {}


def invalidate_calendar_busy_cache(calendar_id: str | None = None) -> None:
    with _BUSY_CACHE_LOCK:
        if calendar_id is None:
            _BUSY_CACHE.clear()
            return
        stale = [k for k in _BUSY_CACHE if k[1] == calendar_id]
        for k in stale:
            _BUSY_CACHE.pop(k, None)


class SimulatedCalendarError(RuntimeError):
    """Raised when live calendar sync is required but no credentials are configured."""


@dataclass(frozen=True)
class TimeSlot:
    start: datetime
    end: datetime

    def label(self) -> str:
        return f"{self.start.strftime('%I:%M %p').lstrip('0')} - {self.end.strftime('%I:%M %p').lstrip('0')}"


@dataclass(frozen=True)
class CalendarBookingResult:
    event_id: str
    html_link: str
    start: datetime
    end: datetime
    dry_run: bool = False


class CalendarService:
    """Checks free/busy slots and inserts property site visits onto Google Calendar."""

    def __init__(
        self,
        *,
        credentials_file: str = "",
        default_calendar_id: str = "primary",
        timezone: str = "Asia/Kolkata",
    ) -> None:
        self._credentials_file = credentials_file.strip()
        self._default_calendar_id = default_calendar_id or "primary"
        self._tz = ZoneInfo(timezone)
        self._dry_run_events: dict[str, list[tuple[datetime, datetime]]] = {}

    @property
    def is_live(self) -> bool:
        return bool(self._credentials_file and Path(self._credentials_file).is_file())

    def _build_client(self) -> Any:
        raw = json.loads(Path(self._credentials_file).read_text(encoding="utf-8"))
        if raw.get("type") == "service_account":
            creds = service_account.Credentials.from_service_account_info(
                raw, scopes=CALENDAR_SCOPES
            )
        else:
            creds = oauth_credentials.Credentials.from_authorized_user_info(
                raw, scopes=CALENDAR_SCOPES
            )
            if creds.expired and creds.refresh_token:
                creds.refresh(Request())
                raw["token"] = creds.token
                if creds.expiry:
                    raw["expiry"] = creds.expiry.isoformat()
                try:
                    Path(self._credentials_file).write_text(
                        json.dumps(raw, indent=2), encoding="utf-8"
                    )
                except OSError:
                    pass
        return build("calendar", "v3", credentials=creds, cache_discovery=False)

    def fetch_busy_intervals(
        self,
        *,
        calendar_id: str | None = None,
        window_start: datetime,
        window_end: datetime,
    ) -> list[tuple[datetime, datetime]]:
        return self._fetch_busy_intervals(
            calendar_id=calendar_id or self._default_calendar_id,
            window_start=window_start,
            window_end=window_end,
        )

    def _fetch_busy_intervals(
        self,
        *,
        calendar_id: str,
        window_start: datetime,
        window_end: datetime,
        use_cache: bool = True,
    ) -> list[tuple[datetime, datetime]]:
        if not self.is_live:
            return [
                (start, end)
                for start, end in self._dry_run_events.get(calendar_id, [])
                if end > window_start and start < window_end
            ]

        cache_key = (
            self._credentials_file,
            calendar_id,
            window_start.isoformat(),
            window_end.isoformat(),
        )
        if use_cache:
            now = _time.monotonic()
            with _BUSY_CACHE_LOCK:
                cached = _BUSY_CACHE.get(cache_key)
                if cached is not None and now < cached[0]:
                    return list(cached[1])

        service = self._build_client()
        body = {
            "timeMin": window_start.isoformat(),
            "timeMax": window_end.isoformat(),
            "items": [{"id": calendar_id}],
        }
        response = service.freebusy().query(body=body).execute()
        busy_items = response.get("calendars", {}).get(calendar_id, {}).get("busy", [])
        intervals: list[tuple[datetime, datetime]] = []
        for entry in busy_items:
            start = datetime.fromisoformat(entry["start"]).astimezone(self._tz)
            end = datetime.fromisoformat(entry["end"]).astimezone(self._tz)
            intervals.append((start, end))
        with _BUSY_CACHE_LOCK:
            if len(_BUSY_CACHE) >= 256:
                _BUSY_CACHE.clear()
            _BUSY_CACHE[cache_key] = (_time.monotonic() + _BUSY_CACHE_TTL, list(intervals))
        return intervals

    def get_available_slots(
        self,
        *,
        target_date: date,
        calendar_id: str | None = None,
        slot_duration_minutes: int = 45,
        start_hour: int = 10,
        end_hour: int = 18,
        min_lead_minutes: int = 15,
    ) -> list[TimeSlot]:
        cal_id = calendar_id or self._default_calendar_id
        window_start = datetime.combine(
            target_date, time(hour=start_hour, minute=0), tzinfo=self._tz
        )
        window_end = datetime.combine(
            target_date, time(hour=end_hour, minute=0), tzinfo=self._tz
        )
        busy = self._fetch_busy_intervals(
            calendar_id=cal_id,
            window_start=window_start,
            window_end=window_end,
        )

        cutoff = datetime.now(self._tz) + timedelta(minutes=max(0, min_lead_minutes))
        slots: list[TimeSlot] = []
        cursor = window_start
        delta = timedelta(minutes=slot_duration_minutes)
        while cursor + delta <= window_end:
            candidate_end = cursor + delta
            if cursor >= cutoff:
                overlaps = any(
                    b_start < candidate_end and b_end > cursor for b_start, b_end in busy
                )
                if not overlaps:
                    slots.append(TimeSlot(start=cursor, end=candidate_end))
            cursor += delta
        return slots

    def book_site_visit(
        self,
        *,
        project_name: str,
        prospect_name: str,
        prospect_phone: str,
        start_time: datetime,
        duration_minutes: int = 45,
        calendar_id: str | None = None,
        notes: str = "",
        allow_dry_run: bool = True,
        event_id: str = "",
    ) -> CalendarBookingResult:
        cal_id = calendar_id or self._default_calendar_id
        localized_start = (
            start_time.replace(tzinfo=self._tz)
            if start_time.tzinfo is None
            else start_time.astimezone(self._tz)
        )
        localized_end = localized_start + timedelta(minutes=duration_minutes)

        busy = self._fetch_busy_intervals(
            calendar_id=cal_id,
            window_start=localized_start,
            window_end=localized_end,
            use_cache=False,
        )
        if any(
            b_start < localized_end and b_end > localized_start
            for b_start, b_end in busy
        ):
            raise ValueError("Requested slot is no longer available on the calendar.")

        if not self.is_live:
            if not allow_dry_run:
                raise SimulatedCalendarError(
                    "Live Google Calendar credentials are not configured; cannot confirm external calendar event."
                )
            event_id = f"dryrun-{uuid4().hex[:12]}"
            self._dry_run_events.setdefault(cal_id, []).append(
                (localized_start, localized_end)
            )
            return CalendarBookingResult(
                event_id=event_id,
                html_link=f"https://calendar.google.com/calendar/event?eid={event_id}",
                start=localized_start,
                end=localized_end,
                dry_run=True,
            )

        service = self._build_client()
        event_body = {
            "summary": f"Site Visit: {project_name} — {prospect_name}",
            "description": (
                f"Prospect: {prospect_name}\n"
                f"Phone: {prospect_phone}\n"
                f"Project: {project_name}\n"
                f"Notes: {notes}"
            ).strip(),
            "start": {
                "dateTime": localized_start.isoformat(),
                "timeZone": str(self._tz),
            },
            "end": {"dateTime": localized_end.isoformat(), "timeZone": str(self._tz)},
        }
        if event_id:
            event_body["id"] = event_id
        try:
            created = service.events().insert(calendarId=cal_id, body=event_body).execute()
        except Exception as exc:
            # Google may have accepted the insert even if its response was lost.
            try:
                matched = event_id and self.event_times(event_id=event_id, calendar_id=cal_id) == (
                    localized_start, localized_end
                )
            except Exception:  # noqa: BLE001 - preserve the ambiguous insert
                matched = False
            if not matched:
                raise RuntimeError("Calendar insert pending reconciliation.") from exc
            created = {"id": event_id}
        invalidate_calendar_busy_cache(cal_id)
        return CalendarBookingResult(
            event_id=created["id"],
            html_link=created.get("htmlLink", ""),
            start=localized_start,
            end=localized_end,
            dry_run=False,
        )

    def reschedule_event(
        self,
        *,
        event_id: str,
        new_start: datetime,
        duration_minutes: int = 45,
        calendar_id: str | None = None,
    ) -> tuple[datetime, datetime]:
        cal_id = calendar_id or self._default_calendar_id
        localized_start = (
            new_start.replace(tzinfo=self._tz)
            if new_start.tzinfo is None
            else new_start.astimezone(self._tz)
        )
        localized_end = localized_start + timedelta(minutes=duration_minutes)

        busy = self._fetch_busy_intervals(
            calendar_id=cal_id,
            window_start=localized_start,
            window_end=localized_end,
            use_cache=False,
        )
        if any(b_start < localized_end and b_end > localized_start for b_start, b_end in busy):
            raise ValueError("Requested reschedule slot is no longer available on the calendar.")

        if event_id and not event_id.startswith("dryrun-"):
            if not self.is_live:
                raise ValueError("Live calendar unavailable.")
            service = self._build_client()
            service.events().patch(
                calendarId=cal_id,
                eventId=event_id,
                body={
                    "start": {"dateTime": localized_start.isoformat(), "timeZone": str(self._tz)},
                    "end": {"dateTime": localized_end.isoformat(), "timeZone": str(self._tz)},
                },
            ).execute()
            invalidate_calendar_busy_cache(cal_id)
        return localized_start, localized_end

    def event_times(self, *, event_id: str, calendar_id: str | None = None) -> tuple[datetime, datetime]:
        if not self.is_live:
            raise SimulatedCalendarError("Live calendar unavailable.")
        cal_id = calendar_id or self._default_calendar_id
        event = self._build_client().events().get(calendarId=cal_id, eventId=event_id).execute()
        if event.get("status") == "cancelled":
            raise ValueError("Calendar event was cancelled.")
        invalidate_calendar_busy_cache(cal_id)
        return datetime.fromisoformat(event["start"]["dateTime"]), datetime.fromisoformat(event["end"]["dateTime"])

    def cancel_event(self, *, event_id: str, calendar_id: str | None = None) -> bool:
        """Return False for an already absent event. Other failures must reach the caller."""
        if not event_id:
            return False
        if event_id.startswith("dryrun-"):
            return True
        if not self.is_live:
            raise SimulatedCalendarError("Live calendar unavailable.")
        cal_id = calendar_id or self._default_calendar_id
        try:
            self._build_client().events().delete(calendarId=cal_id, eventId=event_id).execute()
        except Exception as exc:
            if getattr(getattr(exc, "resp", None), "status", None) not in (404, 410):
                raise
            invalidate_calendar_busy_cache(cal_id)
            return False
        invalidate_calendar_busy_cache(cal_id)
        return True
