"""External integrations: storage, Google Calendar, and WhatsApp/SMS notifications."""

from ireceptionist.integrations.calendar import (
    CalendarBookingResult,
    CalendarService,
    TimeSlot,
)
from ireceptionist.integrations.messaging import (
    ConfirmationReport,
    DispatchResult,
    MessagingDispatcher,
)
from ireceptionist.integrations.storage import (
    CallSessionRecord,
    CallStorage,
    LeadRecord,
    ReturningCallerProfile,
    SiteVisitBookingRecord,
    TranscriptEntry,
    is_placeholder_value,
)

__all__ = [
    "CalendarBookingResult",
    "CalendarService",
    "CallSessionRecord",
    "CallStorage",
    "ConfirmationReport",
    "DispatchResult",
    "LeadRecord",
    "MessagingDispatcher",
    "ReturningCallerProfile",
    "SiteVisitBookingRecord",
    "TimeSlot",
    "TranscriptEntry",
    "is_placeholder_value",
]
