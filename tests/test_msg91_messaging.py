"""Unit tests for MSG91 OTP, SMS Flow, WhatsApp template dispatch, and release gates."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ireceptionist.api.app import create_app
from ireceptionist.api.auth_routes import get_auth_storage
from ireceptionist.integrations.messaging import MessagingDispatcher, _msg91_mobile
from ireceptionist.release_gates import evaluate_release_gates
from ireceptionist.settings import AppSettings, get_settings


def _mock_httpx_post(
    monkeypatch: pytest.MonkeyPatch,
    responses: list[tuple[int, dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Capture `httpx.AsyncClient.post` calls and return queued `(status_code, json_body)` responses."""
    recorded: list[dict[str, Any]] = []
    queue = list(responses)

    async def _fake_post(
        self: httpx.AsyncClient,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
        json: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> httpx.Response:
        recorded.append(
            {
                "url": url,
                "headers": headers or {},
                "params": params or {},
                "json": json or {},
            }
        )
        status_code, body = queue.pop(0) if queue else (200, {"type": "success"})
        request = httpx.Request("POST", url)
        return httpx.Response(status_code=status_code, json=body, request=request)

    monkeypatch.setattr(httpx.AsyncClient, "post", _fake_post)
    return recorded


def test_msg91_mobile_normalization() -> None:
    assert _msg91_mobile("+919848011223") == "919848011223"
    assert _msg91_mobile("9848011223") == "919848011223"
    assert _msg91_mobile("+91 98480-11223") == "919848011223"
    assert _msg91_mobile("+14155550100") == "14155550100"


@pytest.mark.asyncio
async def test_msg91_send_otp_success_and_http200_error_detection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _mock_httpx_post(
        monkeypatch,
        [
            (200, {"request_id": "req_123", "type": "success"}),
            (200, {"message": "The provided flow ID or template ID is invalid.", "type": "error"}),
        ],
    )
    dispatcher = MessagingDispatcher(
        provider="msg91",
        msg91_auth_key="auth_test_123",
        msg91_otp_template_id="tpl_otp_1",
        msg91_otp_expiry_minutes=10,
    )

    ok = await dispatcher.send_otp(to_phone="+919848011223", otp="456789")
    assert ok is True
    assert dispatcher.last_error == ""
    assert len(calls) == 1
    assert calls[0]["url"] == "https://control.msg91.com/api/v5/otp"
    assert calls[0]["headers"]["authkey"] == "auth_test_123"
    assert calls[0]["params"] == {
        "template_id": "tpl_otp_1",
        "mobile": "919848011223",
        "otp": "456789",
        "otp_expiry": "10",
    }

    failed = await dispatcher.send_otp(to_phone="+919848011223", otp="456789")
    assert failed is False
    assert "template ID is invalid" in dispatcher.last_error


@pytest.mark.asyncio
async def test_msg91_send_otp_whatsapp_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _mock_httpx_post(
        monkeypatch,
        [(200, {"status": "success", "hasError": False, "request_id": "wa_req_1"})],
    )
    dispatcher = MessagingDispatcher(
        provider="msg91",
        msg91_auth_key="auth_test_123",
        msg91_whatsapp_integrated_number="+919000011111",
        msg91_whatsapp_otp_template="otp_verification",
        msg91_whatsapp_language_code="en",
    )

    ok = await dispatcher.send_otp(to_phone="9848011223", otp="112233")
    assert ok is True
    assert calls[0]["url"] == "https://control.msg91.com/api/v5/whatsapp/whatsapp-outbound-message/bulk/"
    body = calls[0]["json"]
    assert body["integrated_number"] == "919000011111"
    tpl = body["payload"]["template"]
    assert tpl["name"] == "otp_verification"
    assert tpl["to_and_components"][0]["to"] == ["919848011223"]
    assert tpl["to_and_components"][0]["components"] == {
        "body_1": {"type": "text", "value": "112233"}
    }


@pytest.mark.asyncio
async def test_msg91_send_otp_whatsapp_auth_copy_button(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _mock_httpx_post(
        monkeypatch,
        [(200, {"status": "success", "hasError": False, "request_id": "wa_req_auth_1"})],
    )
    dispatcher = MessagingDispatcher(
        provider="msg91",
        msg91_auth_key="auth_test_123",
        msg91_whatsapp_integrated_number="+919000011111",
        msg91_whatsapp_otp_template="otp_verification_auth",
        msg91_whatsapp_otp_copy_button=True,
        msg91_whatsapp_language_code="en",
    )

    ok = await dispatcher.send_otp(to_phone="9848011223", otp="112233")
    assert ok is True
    tpl = calls[0]["json"]["payload"]["template"]
    assert tpl["name"] == "otp_verification_auth"
    assert tpl["to_and_components"][0]["components"] == {
        "body_1": {"type": "text", "value": "112233"},
        "button_1": {"subtype": "url", "type": "text", "value": "112233"},
    }


@pytest.mark.asyncio
async def test_msg91_visit_confirmations_whatsapp_and_sms_flow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _mock_httpx_post(
        monkeypatch,
        [
            (200, {"status": "success", "hasError": False, "request_id": "wa_1"}),
            (200, {"message": "flow_1", "type": "success"}),
            (200, {"status": "success", "hasError": False, "request_id": "wa_2"}),
            (200, {"message": "flow_2", "type": "success"}),
        ],
    )
    dispatcher = MessagingDispatcher(
        provider="msg91",
        msg91_auth_key="auth_test_123",
        msg91_sms_template_id="sms_visit_tpl",
        msg91_sms_agent_template_id="sms_agent_tpl",
        msg91_whatsapp_integrated_number="919000011111",
        msg91_whatsapp_visit_template="visit_confirmed",
        msg91_whatsapp_alert_template="visit_reminder_alert",
        msg91_whatsapp_visit_vars="prospect_name,project_name,visit_time",
    )

    report = await dispatcher.send_visit_confirmations(
        agency_name="Darion Realty",
        project_name="Darion Meadows",
        visit_time_display="15 Dec 2026, 10:00 AM",
        prospect_name="Rohan Rao",
        prospect_phone="+919900112233",
        agent_name="Pavan",
        agent_phone="+919876543210",
        manage_url="https://app.example/visit/123",
    )
    assert report.whatsapp_count == 2
    assert report.sms_count == 2
    assert len(calls) == 4

    # 1. Prospect WhatsApp uses custom 3-var subset
    prospect_wa = calls[0]["json"]["payload"]["template"]
    assert prospect_wa["name"] == "visit_confirmed"
    assert prospect_wa["to_and_components"][0]["components"] == {
        "body_1": {"type": "text", "value": "Rohan Rao"},
        "body_2": {"type": "text", "value": "Darion Meadows"},
        "body_3": {"type": "text", "value": "15 Dec 2026, 10:00 AM"},
    }

    # 2. Prospect SMS Flow
    prospect_sms = calls[1]["json"]
    assert prospect_sms["template_id"] == "sms_visit_tpl"
    assert prospect_sms["recipients"][0]["mobiles"] == "919900112233"
    assert prospect_sms["recipients"][0]["VAR1"] == "Rohan Rao"
    assert prospect_sms["recipients"][0]["project_name"] == "Darion Meadows"

    # 3. Agent WhatsApp falls back to visit_reminder_alert when agent template is unset
    agent_wa = calls[2]["json"]["payload"]["template"]
    assert agent_wa["name"] == "visit_reminder_alert"
    assert "Rohan Rao" in agent_wa["to_and_components"][0]["components"]["body_1"]["value"]

    # 4. Agent SMS Flow uses sms_agent_tpl
    agent_sms = calls[3]["json"]
    assert agent_sms["template_id"] == "sms_agent_tpl"
    assert agent_sms["recipients"][0]["mobiles"] == "919876543210"


@pytest.mark.asyncio
async def test_msg91_system_alert_falls_back_to_sms_when_wa_unconfigured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _mock_httpx_post(
        monkeypatch,
        [(200, {"message": "flow_alert_1", "type": "success"})],
    )
    dispatcher = MessagingDispatcher(
        provider="msg91",
        msg91_auth_key="auth_test_123",
        msg91_sms_template_id="sms_default_tpl",
        msg91_sms_alert_template_id="sms_alert_tpl",
    )

    res = await dispatcher.send_system_alert(
        recipient_phone="+919876543210",
        message="80% monthly voice quota reached.",
    )
    assert res is not None
    assert res.delivered is True
    assert res.channel == "sms"
    assert len(calls) == 1
    assert calls[0]["url"] == "https://control.msg91.com/api/v5/flow"
    assert calls[0]["json"]["template_id"] == "sms_alert_tpl"
    assert calls[0]["json"]["recipients"][0]["VAR1"] == "80% monthly voice quota reached."


def test_msg91_auth_route_otp_override_and_release_gates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _mock_httpx_post(
        monkeypatch,
        [(200, {"request_id": "req_signup", "type": "success"})],
    )
    shutil.copytree("configs/clients", tmp_path / "clients")
    get_auth_storage.cache_clear()
    settings = AppSettings(
        _env_file=None,
        app_env="test",
        auth_mode="enforced",
        auth_session_secret="msg91-otp-test-secret-at-least-32chars!",
        client_configs_dir=tmp_path / "clients",
        messaging_provider="dry_run",
        otp_provider="msg91",
        msg91_auth_key="auth_test_123",
        msg91_otp_template_id="tpl_otp_signup",
        database_url="",
    )
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    client = TestClient(app)
    try:
        signup = client.post(
            "/api/v1/auth/signup",
            json={
                "full_name": "MSG91 Owner",
                "email": "msg91_owner@darion.example",
                "phone": "+919848055667",
                "password": "StrongPassword!1",
                "agency_name": "MSG91 Realty",
                "vertical": "real_estate",
                "city": "Hyderabad",
            },
        )
        assert signup.status_code == 201
        assert signup.json()["otp_sent"] is True
        assert "dev_otp_preview" not in signup.json()
        assert len(calls) == 1
        assert calls[0]["params"]["mobile"] == "919848055667"
        assert calls[0]["params"]["template_id"] == "tpl_otp_signup"
    finally:
        app.dependency_overrides.clear()

    gate_ok = evaluate_release_gates(
        AppSettings(
            _env_file=None,
            app_env="production",
            auth_mode="enforced",
            messaging_provider="msg91",
            msg91_auth_key="auth_test_123",
            msg91_sms_template_id="tpl_sms_1",
            database_url="",
        )
    )
    assert gate_ok["gates"]["C"]["checks"]["live_messaging_configured"] is True

    gate_missing = evaluate_release_gates(
        AppSettings(
            _env_file=None,
            app_env="production",
            auth_mode="enforced",
            messaging_provider="msg91",
            msg91_auth_key="auth_test_123",
            database_url="",
        )
    )
    assert gate_missing["gates"]["C"]["checks"]["live_messaging_configured"] is False
