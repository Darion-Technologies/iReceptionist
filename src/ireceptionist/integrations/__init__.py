"""External integrations: storage, Google Calendar, and WhatsApp/SMS notifications."""

from ireceptionist.integrations.calendar import (
    CalendarBookingResult,
    CalendarService,
    SimulatedCalendarError,
    TimeSlot,
)
from ireceptionist.integrations.messaging import (
    ConfirmationReport,
    DispatchResult,
    MessagingDispatcher,
)
from ireceptionist.integrations.storage import (
    BookingConflictError,
    CallSessionRecord,
    CallStorage,
    LeadRecord,
    ReturningCallerProfile,
    SiteVisitBookingRecord,
    TranscriptEntry,
    is_placeholder_value,
)

__all__ = [
    "BookingConflictError",
    "CalendarBookingResult",
    "CalendarService",
    "CallSessionRecord",
    "CallStorage",
    "ConfirmationReport",
    "DispatchResult",
    "LeadRecord",
    "MessagingDispatcher",
    "ReturningCallerProfile",
    "SimulatedCalendarError",
    "SiteVisitBookingRecord",
    "TimeSlot",
    "TranscriptEntry",
    "is_placeholder_value",
]
