"""Visit ID and status wording in WhatsApp confirmations."""

from ireceptionist.integrations.messaging import (
    MessagingDispatcher,
    visit_reference,
    visit_status_label,
)


def test_visit_reference_is_short_and_stable():
    assert visit_reference("1a2b3c4d-0000-0000-0000-000000000000") == "VIS-1A2B3C4D"
    assert visit_reference("") == ""


def test_status_labels():
    assert visit_status_label("confirmed") == "Confirmed"
    assert "awaiting" in visit_status_label("reconciliation_required")


async def _send(status: str) -> str:
    d = MessagingDispatcher(provider="dry_run")
    await d.send_visit_confirmations(
        agency_name="Acme", project_name="Sky", visit_time_display="14 Dec, 11:00 AM",
        prospect_name="Asha", prospect_phone="+919800000001", agent_name="RM",
        agent_phone="", booking_id="1a2b3c4d-0000-0000-0000-000000000000",
        confirmation_status=status, sms_enabled=False,
    )
    return d.sent_messages[0]["message"]


async def test_confirmed_message_has_id():
    msg = await _send("confirmed")
    assert "VIS-1A2B3C4D" in msg and "is confirmed" in msg


async def test_pending_message_not_claimed_confirmed():
    msg = await _send("reconciliation_required")
    assert "VIS-1A2B3C4D" in msg and "is confirmed" not in msg


async def test_msg91_brochure_payload_includes_document_and_visit_id(monkeypatch):
    captured = {}

    class _FakeResp:
        content = b'{"type": "success"}'

        def raise_for_status(self):
            return None

        def json(self):
            return {"type": "success"}

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, headers=None, params=None, json=None):
            captured["url"] = url
            captured["json"] = json
            return _FakeResp()

    import httpx

    monkeypatch.setattr(httpx, "AsyncClient", _FakeClient)
    d = MessagingDispatcher(
        provider="msg91",
        msg91_auth_key="test-key",
        msg91_whatsapp_integrated_number="918332037023",
        msg91_whatsapp_brochure_template="irecep_post_call_brochure",
        msg91_whatsapp_brochure_url="https://example.com/sky.pdf",
    )
    res = await d.send_brochure_message(
        prospect_name="Asha",
        prospect_phone="+919800000001",
        listing_details="Sky Villas, Kokapet",
        brochure_filename="sky_villas.pdf",
        booking_id="1a2b3c4d-0000-0000-0000-000000000000",
        confirmation_status="confirmed",
        visit_time_display="14 Dec 2026 11:00 IST",
    )
    assert res is not None and res.delivered is True
    assert captured["url"].endswith("/whatsapp/whatsapp-outbound-message/bulk/")
    tpl = captured["json"]["payload"]["template"]
    assert tpl["name"] == "irecep_post_call_brochure"
    comps = tpl["to_and_components"][0]["components"]
    assert comps["header_1"] == {
        "type": "document",
        "value": "https://example.com/sky.pdf",
        "filename": "sky_villas.pdf",
    }
    assert comps["body_1"]["value"] == "Asha"
    assert "Confirmed" in comps["body_2"]["value"]
    assert "VIS-1A2B3C4D" in comps["body_2"]["value"]
    assert comps["body_3"]["value"] == "Sky Villas, Kokapet"


async def test_brochure_without_booking_uses_no_visit_booked():
    d = MessagingDispatcher(
        provider="dry_run",
        msg91_whatsapp_brochure_template="irecep_post_call_brochure",
        msg91_whatsapp_brochure_url="https://example.com/default.pdf",
    )
    res = await d.send_brochure_message(
        prospect_name="Ravi",
        prospect_phone="+919800000002",
        listing_details="Open plots, Mokila",
    )
    assert res is not None and res.delivered is True
    msg = d.sent_messages[0]["message"]
    assert "No visit booked" in msg
    assert "https://example.com/default.pdf" in msg


def test_tool_arg_coercion_handles_llm_string_literals():
    from ireceptionist.agent.tools import _coerce_bool, _coerce_optional_int

    assert _coerce_optional_int("null") is None
    assert _coerce_optional_int("None") is None
    assert _coerce_optional_int("") is None
    assert _coerce_optional_int("5000000") == 5000000
    assert _coerce_optional_int("50,00,000") == 5000000
    assert _coerce_optional_int(8500000) == 8500000
    assert _coerce_bool("true") is True
    assert _coerce_bool("false") is False
    assert _coerce_bool(True) is True
