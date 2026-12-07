from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from ireceptionist.integrations import (
    CalendarService,
    CallStorage,
    MessagingDispatcher,
)


def test_calendar_dry_run_availability_and_conflict_guard() -> None:
    cal = CalendarService(timezone="Asia/Kolkata")
    target = date(2026, 12, 15)
    slots = cal.get_available_slots(target_date=target, slot_duration_minutes=45)
    assert len(slots) >= 8

    chosen = slots[0]
    booking = cal.book_site_visit(
        project_name="Darion Meadows",
        prospect_name="Rohan Rao",
        prospect_phone="+919900112233",
        start_time=chosen.start,
        duration_minutes=45,
    )
    assert booking.dry_run is True
    assert booking.event_id.startswith("dryrun-")

    with pytest.raises(ValueError, match="no longer available"):
        cal.book_site_visit(
            project_name="Darion Meadows",
            prospect_name="Another Caller",
            prospect_phone="+919900112244",
            start_time=chosen.start,
            duration_minutes=45,
        )

    remaining_slots = cal.get_available_slots(
        target_date=target, slot_duration_minutes=45
    )
    assert chosen not in remaining_slots


@pytest.mark.asyncio
async def test_messaging_dry_run_dispatches_to_both_parties() -> None:
    dispatcher = MessagingDispatcher(provider="dry_run")
    report = await dispatcher.send_visit_confirmations(
        agency_name="Darion Signature Estates",
        project_name="Darion Meadows",
        visit_time_display="15 Dec 2026, 10:00 AM",
        prospect_name="Rohan Rao",
        prospect_phone="+919900112233",
        agent_name="Pavan Darivemula",
        agent_phone="+919876543210",
    )
    assert report.whatsapp_sent is True
    assert report.sms_sent is True
    assert len(dispatcher.sent_messages) == 4


def test_storage_memory_lifecycle() -> None:
    storage = CallStorage()
    session = storage.create_call_session(
        client_id="darion_demo_realty",
        room_name="room-123",
        caller_number="+919900112233",
        called_did="+914012345678",
    )
    storage.append_transcript(
        call_session_id=session.id,
        speaker="caller",
        content="Looking for a plot in Mokila under 75 lakhs.",
    )
    lead = storage.save_lead(
        client_id="darion_demo_realty",
        caller_name="Rohan Rao",
        caller_phone="+919900112233",
        budget_min_inr=6_000_000,
        budget_max_inr=7_500_000,
        preferred_locations=["Mokila"],
        asset_category="open_plots",
        acquisition_timeline="immediate_0_3_months",
        qualification_status="qualified",
        call_session_id=session.id,
    )
    start = datetime(2026, 12, 15, 10, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
    end = datetime(2026, 12, 15, 10, 45, tzinfo=ZoneInfo("Asia/Kolkata"))
    storage.save_booking(
        client_id="darion_demo_realty",
        project_name="Darion Meadows",
        scheduled_start=start,
        scheduled_end=end,
        calendar_event_id="dryrun-abc",
        lead_id=lead.id,
        call_session_id=session.id,
        whatsapp_dispatched=True,
        sms_dispatched=True,
    )
    storage.complete_call_session(session.id)
    assert len(storage.get_transcript(session.id)) == 1
    assert len(storage.list_leads("darion_demo_realty")) == 1
    assert len(storage.list_bookings("darion_demo_realty")) == 1


def test_storage_sqlite_cross_process_persistence(tmp_path) -> None:
    db_file = str(tmp_path / "shared.db")
    worker_storage = CallStorage(sqlite_path=db_file)
    session = worker_storage.create_call_session(
        client_id="darion_demo_realty",
        room_name="call-shared-1",
        caller_number="+917702856454",
    )
    worker_storage.append_transcript(
        call_session_id=session.id,
        speaker="caller",
        content="Looking for plots in Mokila.",
    )
    lead = worker_storage.save_lead(
        client_id="darion_demo_realty",
        caller_name="Karthik",
        caller_phone="+917702856454",
        budget_min_inr=5_000_000,
        budget_max_inr=7_500_000,
        preferred_locations=["Mokila"],
        asset_category="open_plots",
        acquisition_timeline="immediate_0_3_months",
        qualification_status="qualified",
        call_session_id=session.id,
    )
    start = datetime(2026, 12, 15, 16, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
    end = datetime(2026, 12, 15, 16, 45, tzinfo=ZoneInfo("Asia/Kolkata"))
    booking = worker_storage.save_booking(
        client_id="darion_demo_realty",
        project_name="Darion Meadows",
        scheduled_start=start,
        scheduled_end=end,
        calendar_event_id="dryrun-xyz",
        lead_id=lead.id,
        call_session_id=session.id,
    )

    api_storage = CallStorage(sqlite_path=db_file)
    assert len(api_storage.list_call_sessions("darion_demo_realty")) == 1
    assert len(api_storage.get_transcript(session.id)) == 1
    assert len(api_storage.list_leads("darion_demo_realty")) == 1
    assert api_storage.list_bookings("darion_demo_realty")[0].id == booking.id
