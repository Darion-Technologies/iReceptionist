import asyncio
import json

import httpx
import pytest

from ireceptionist.agent.call_review import action_description, summarize_call
from ireceptionist.integrations.storage import CallStorage, TranscriptEntry
from ireceptionist.settings import AppSettings


def test_action_result_excludes_private_tool_fields():
    result = json.dumps(
        {
            "confirmation_status": "confirmed",
            "visit_time": "Monday 3 pm",
            "caller_phone": "private",
            "calendar_event_id": "internal",
        }
    )
    assert (
        action_description("book_site_visit", result, False)
        == "Booking · confirmed · Monday 3 pm"
    )
    assert action_description("book_site_visit", result, True) == "Booking · failed"
    assert (
        action_description("send_whatsapp_now", '{"status":"sending"}', False)
        == "WhatsApp message · sending"
    )


def test_summary_includes_late_corrections_and_falls_back(monkeypatch):
    entries = [
        TranscriptEntry("id", "caller", "Could I book Monday?"),
        TranscriptEntry("id", "agent", "What time?"),
        TranscriptEntry("id", "caller", "Actually Tuesday at 4 pm."),
        TranscriptEntry("id", "tool", "Booking · confirmed · Tuesday 4 pm"),
    ]
    settings = AppSettings(app_env="development", openai_api_key="test", _env_file=None)
    recap = "Request: Visit.\nOutcome: Tuesday 4 pm confirmed.\nNext step: Attend."

    async def respond(self, url, **kwargs):
        assert "Actually Tuesday" in kwargs["json"]["messages"][1]["content"]
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": recap}}]},
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", respond)
    assert asyncio.run(summarize_call(entries, "openai", "test", settings)) == (
        recap,
        "ai",
    )

    async def timeout(self, url, **kwargs):
        raise httpx.ReadTimeout("timeout")

    monkeypatch.setattr(httpx.AsyncClient, "post", timeout)
    text, source = asyncio.run(summarize_call(entries, "openai", "test", settings))
    assert source == "activity"
    assert "Tuesday 4 pm" in text


@pytest.mark.parametrize("sqlite", [False, True])
def test_erased_call_cannot_regain_summary(tmp_path, sqlite):
    store = (
        CallStorage(sqlite_path=str(tmp_path / "calls.db")) if sqlite else CallStorage()
    )
    call = store.create_call_session(
        client_id="demo", room_name="test", caller_number="+919876543210"
    )
    store.update_call_metadata(
        call.id, {"call_summary": "private", "direction": "inbound"}
    )
    store.erase_caller_pii("demo", call.caller_number)
    store.update_call_metadata(call.id, {"call_summary": "late"})
    assert store.get_call_session(call.id).metadata == {"direction": "inbound"}
