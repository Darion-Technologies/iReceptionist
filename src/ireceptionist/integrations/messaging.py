"""WhatsApp and SMS confirmation dispatchers (Twilio, Gupshup, Plivo, custom webhook, or dry-run)."""

from __future__ import annotations

import ipaddress
import logging
import re
import socket
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal
from urllib.parse import urlparse

import httpx

if TYPE_CHECKING:
    from ireceptionist.settings import AppSettings

logger = logging.getLogger(__name__)
MessagingProvider = Literal["dry_run", "twilio", "gupshup", "plivo", "msg91", "webhook"]
_MSG91_BASE_URL = "https://control.msg91.com/api/v5"
_BLOCKED_WEBHOOK_HOSTS = {"localhost", "metadata.google.internal"}


def validate_outbound_webhook_url(url: str) -> str:
    """Validate an outbound tenant webhook URL against SSRF targets."""
    raw = (url or "").strip()
    if not raw:
        return ""
    parsed = urlparse(raw)
    if parsed.scheme.lower() != "https":
        raise ValueError("Notification webhook URL must use https://.")
    host = (parsed.hostname or "").strip().lower()
    if not host or host in _BLOCKED_WEBHOOK_HOSTS or host.endswith((".local", ".internal")):
        raise ValueError("Notification webhook URL host is not permitted.")
    try:
        ip_obj = ipaddress.ip_address(host)
        ips = [ip_obj]
    except ValueError:
        try:
            addr_info = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
            ips = [ipaddress.ip_address(item[4][0]) for item in addr_info]
        except OSError:
            ips = []
    for ip_val in ips:
        if (
            ip_val.is_private
            or ip_val.is_loopback
            or ip_val.is_link_local
            or ip_val.is_multicast
            or ip_val.is_reserved
            or ip_val.is_unspecified
        ):
            raise ValueError("Notification webhook URL cannot target private or internal IP addresses.")
    return raw


def _msg91_mobile(phone: str) -> str:
    """Normalize a phone number to digits-only international format expected by MSG91."""
    digits = "".join(ch for ch in phone.strip() if ch.isdigit())
    if len(digits) == 10 and digits[0] in {"6", "7", "8", "9"}:
        return f"91{digits}"
    return digits


def _msg91_extract_error(payload: Any) -> str:
    """Return an error string if an MSG91 JSON payload reports failure even on HTTP 200."""
    if not isinstance(payload, dict):
        return ""
    msg_type = str(payload.get("type", "")).strip().lower()
    status = str(payload.get("status", "")).strip().lower()
    has_error = bool(payload.get("hasError"))
    errors = payload.get("errors")
    if msg_type == "error" or status == "error" or has_error or (errors not in (None, "", [], {})):
        detail = payload.get("message") or errors or payload
        return str(detail)[:300]
    return ""


def _build_wa_body_components(values: list[str]) -> dict[str, dict[str, str]]:
    """Build positional WhatsApp template body components (`body_1`, `body_2`, ...)."""
    return {
        f"body_{idx}": {"type": "text", "value": (val.strip() or "-")}
        for idx, val in enumerate(values, start=1)
    }


def _select_template_values(
    fields: dict[str, str], spec: str, default_keys: list[str]
) -> list[str]:
    """Resolve ordered template variable values from an optional comma-separated field list."""
    keys = [item.strip() for item in spec.split(",") if item.strip()] if spec.strip() else default_keys
    return [fields.get(key, "") for key in keys]


def _build_sms_vars(fields: dict[str, str], positional_values: list[str]) -> dict[str, str]:
    """Combine named visit fields with positional `VAR1..VARn` / `var1..varn` keys for MSG91 Flow."""
    merged = dict(fields)
    for idx, val in enumerate(positional_values, start=1):
        merged[f"VAR{idx}"] = val
        merged[f"var{idx}"] = val
    return merged


@dataclass
class DispatchResult:
    channel: Literal["whatsapp", "sms", "webhook"]
    recipient: str
    delivered: bool
    provider: str
    detail: str = ""


@dataclass
class ConfirmationReport:
    results: list[DispatchResult] = field(default_factory=list)

    @property
    def whatsapp_count(self) -> int:
        return sum(1 for r in self.results if r.channel == "whatsapp" and r.delivered)

    @property
    def sms_count(self) -> int:
        return sum(1 for r in self.results if r.channel == "sms" and r.delivered)

    @property
    def whatsapp_sent(self) -> bool:
        return self.whatsapp_count > 0

    @property
    def sms_sent(self) -> bool:
        return self.sms_count > 0


class MessagingDispatcher:
    """Sends instant WhatsApp/SMS visit confirmations to both prospect and agent."""

    def __init__(
        self,
        *,
        provider: str = "dry_run",
        twilio_account_sid: str = "",
        twilio_auth_token: str = "",
        twilio_whatsapp_from: str = "",
        twilio_sms_from: str = "",
        gupshup_api_key: str = "",
        gupshup_app_name: str = "",
        gupshup_source_number: str = "",
        plivo_auth_id: str = "",
        plivo_auth_token: str = "",
        plivo_sms_from: str = "",
        msg91_auth_key: str = "",
        msg91_otp_template_id: str = "",
        msg91_otp_expiry_minutes: int = 10,
        msg91_sms_template_id: str = "",
        msg91_sms_agent_template_id: str = "",
        msg91_sms_alert_template_id: str = "",
        msg91_whatsapp_integrated_number: str = "",
        msg91_whatsapp_visit_template: str = "",
        msg91_whatsapp_agent_template: str = "",
        msg91_whatsapp_alert_template: str = "",
        msg91_whatsapp_otp_template: str = "",
        msg91_whatsapp_otp_copy_button: bool = False,
        msg91_whatsapp_language_code: str = "en",
        msg91_whatsapp_visit_vars: str = "",
        msg91_whatsapp_agent_vars: str = "",
        timeout_seconds: float = 10.0,
    ) -> None:
        self._provider = provider.lower().strip() or "dry_run"
        self._twilio_sid = twilio_account_sid
        self._twilio_token = twilio_auth_token
        self._twilio_wa_from = twilio_whatsapp_from
        self._twilio_sms_from = twilio_sms_from
        self._gupshup_key = gupshup_api_key
        self._gupshup_app = gupshup_app_name
        self._gupshup_source = gupshup_source_number
        self._plivo_auth_id = plivo_auth_id
        self._plivo_auth_token = plivo_auth_token
        self._plivo_sms_from = plivo_sms_from
        self._msg91_auth_key = msg91_auth_key.strip()
        self._msg91_otp_template_id = msg91_otp_template_id.strip()
        self._msg91_otp_expiry_minutes = max(1, int(msg91_otp_expiry_minutes))
        self._msg91_sms_template_id = msg91_sms_template_id.strip()
        self._msg91_sms_agent_template_id = msg91_sms_agent_template_id.strip()
        self._msg91_sms_alert_template_id = msg91_sms_alert_template_id.strip()
        self._msg91_wa_number = msg91_whatsapp_integrated_number.strip()
        self._msg91_wa_visit_template = msg91_whatsapp_visit_template.strip()
        self._msg91_wa_agent_template = msg91_whatsapp_agent_template.strip()
        self._msg91_wa_alert_template = msg91_whatsapp_alert_template.strip()
        self._msg91_wa_otp_template = msg91_whatsapp_otp_template.strip()
        self._msg91_wa_otp_copy_button = bool(msg91_whatsapp_otp_copy_button)
        self._msg91_wa_lang = msg91_whatsapp_language_code.strip() or "en"
        self._msg91_wa_visit_vars = msg91_whatsapp_visit_vars.strip()
        self._msg91_wa_agent_vars = msg91_whatsapp_agent_vars.strip()
        self._timeout = timeout_seconds
        self.last_error: str = ""
        self.sent_messages: list[dict[str, str]] = []

    @classmethod
    def from_settings(
        cls, settings: AppSettings, *, provider: str | None = None
    ) -> MessagingDispatcher:
        """Build a dispatcher from runtime `AppSettings`, optionally overriding the provider."""
        return cls(
            provider=(provider if provider is not None else settings.messaging_provider),
            twilio_account_sid=settings.twilio_account_sid,
            twilio_auth_token=settings.twilio_auth_token,
            twilio_whatsapp_from=settings.twilio_whatsapp_from,
            twilio_sms_from=settings.twilio_sms_from,
            gupshup_api_key=settings.gupshup_api_key,
            gupshup_app_name=settings.gupshup_app_name,
            gupshup_source_number=settings.gupshup_source_number,
            plivo_auth_id=settings.plivo_auth_id,
            plivo_auth_token=settings.plivo_auth_token,
            plivo_sms_from=settings.plivo_sms_from.strip() or settings.plivo_did_number.strip(),
            msg91_auth_key=settings.msg91_auth_key,
            msg91_otp_template_id=settings.msg91_otp_template_id,
            msg91_otp_expiry_minutes=settings.msg91_otp_expiry_minutes,
            msg91_sms_template_id=settings.msg91_sms_template_id,
            msg91_sms_agent_template_id=settings.msg91_sms_agent_template_id,
            msg91_sms_alert_template_id=settings.msg91_sms_alert_template_id,
            msg91_whatsapp_integrated_number=settings.msg91_whatsapp_integrated_number,
            msg91_whatsapp_visit_template=settings.msg91_whatsapp_visit_template,
            msg91_whatsapp_agent_template=settings.msg91_whatsapp_agent_template,
            msg91_whatsapp_alert_template=settings.msg91_whatsapp_alert_template,
            msg91_whatsapp_otp_template=settings.msg91_whatsapp_otp_template,
            msg91_whatsapp_otp_copy_button=settings.msg91_whatsapp_otp_copy_button,
            msg91_whatsapp_language_code=settings.msg91_whatsapp_language_code,
            msg91_whatsapp_visit_vars=settings.msg91_whatsapp_visit_vars,
            msg91_whatsapp_agent_vars=settings.msg91_whatsapp_agent_vars,
        )

    async def _send_twilio(
        self, *, to_number: str, from_number: str, body: str
    ) -> bool:
        if not (self._twilio_sid and self._twilio_token and from_number):
            return False
        url = f"https://api.twilio.com/2010-04-01/Accounts/{self._twilio_sid}/Messages.json"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                url,
                auth=(self._twilio_sid, self._twilio_token),
                data={"To": to_number, "From": from_number, "Body": body},
            )
            resp.raise_for_status()
        return True

    async def _send_gupshup_whatsapp(self, *, to_number: str, body: str) -> bool:
        if not (self._gupshup_key and self._gupshup_app and self._gupshup_source):
            return False
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                "https://api.gupshup.io/wa/api/v1/msg",
                headers={"apikey": self._gupshup_key},
                data={
                    "channel": "whatsapp",
                    "source": self._gupshup_source.lstrip("+"),
                    "destination": to_number.lstrip("+"),
                    "src.name": self._gupshup_app,
                    "message": body,
                },
            )
            resp.raise_for_status()
        return True

    async def _send_plivo_sms(
        self, *, to_number: str, from_number: str, body: str
    ) -> bool:
        if not (self._plivo_auth_id and self._plivo_auth_token and from_number):
            self.last_error = "Plivo SMS credentials or sender number (PLIVO_SMS_FROM / PLIVO_DID_NUMBER) are missing."
            return False
        url = f"https://api.plivo.com/v1/Account/{self._plivo_auth_id}/Message/"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                url,
                auth=(self._plivo_auth_id, self._plivo_auth_token),
                json={
                    "src": from_number,
                    "dst": to_number,
                    "text": body,
                },
            )
            resp.raise_for_status()
        return True

    async def _msg91_post(
        self,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
    ) -> bool:
        if not self._msg91_auth_key:
            self.last_error = "MSG91 auth key (MSG91_AUTH_KEY) is missing."
            return False
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                f"{_MSG91_BASE_URL}{path}",
                headers={
                    "authkey": self._msg91_auth_key,
                    "accept": "application/json",
                    "content-type": "application/json",
                },
                params=params,
                json=json_body if json_body is not None else {},
            )
            resp.raise_for_status()
            if resp.content:
                try:
                    err = _msg91_extract_error(resp.json())
                except ValueError:
                    err = ""
                if err:
                    self.last_error = f"msg91 API error: {err}"
                    return False
        return True

    async def _send_msg91_otp(self, *, to_number: str, otp: str) -> bool:
        if not (self._msg91_auth_key and self._msg91_otp_template_id):
            self.last_error = "MSG91 auth key or MSG91_OTP_TEMPLATE_ID is missing."
            return False
        mobile = _msg91_mobile(to_number)
        if not mobile:
            self.last_error = "Invalid recipient phone number for MSG91 OTP."
            return False
        return await self._msg91_post(
            "/otp",
            params={
                "template_id": self._msg91_otp_template_id,
                "mobile": mobile,
                "otp": otp,
                "otp_expiry": str(self._msg91_otp_expiry_minutes),
            },
            json_body={},
        )

    async def _send_msg91_sms(
        self,
        *,
        to_number: str,
        template_id: str,
        variables: dict[str, str],
    ) -> bool:
        if not (self._msg91_auth_key and template_id):
            self.last_error = "MSG91 auth key or SMS template ID (MSG91_SMS_TEMPLATE_ID) is missing."
            return False
        mobile = _msg91_mobile(to_number)
        if not mobile:
            self.last_error = "Invalid recipient phone number for MSG91 SMS."
            return False
        recipient: dict[str, str] = {"mobiles": mobile, **variables}
        return await self._msg91_post(
            "/flow",
            json_body={"template_id": template_id, "recipients": [recipient]},
        )

    async def _send_msg91_whatsapp_template(
        self,
        *,
        to_number: str,
        template_name: str,
        body_values: list[str],
        button_components: dict[str, dict[str, str]] | None = None,
    ) -> bool:
        if not (self._msg91_auth_key and self._msg91_wa_number and template_name):
            self.last_error = (
                "MSG91 auth key, MSG91_WHATSAPP_INTEGRATED_NUMBER, or WhatsApp template name is missing."
            )
            return False
        mobile = _msg91_mobile(to_number)
        integrated = _msg91_mobile(self._msg91_wa_number)
        if not (mobile and integrated):
            self.last_error = "Invalid recipient or integrated WhatsApp number for MSG91."
            return False
        components = _build_wa_body_components(body_values)
        if button_components:
            components.update(button_components)
        payload = {
            "integrated_number": integrated,
            "content_type": "template",
            "payload": {
                "messaging_product": "whatsapp",
                "type": "template",
                "template": {
                    "name": template_name,
                    "language": {
                        "code": self._msg91_wa_lang,
                        "policy": "deterministic",
                    },
                    "to_and_components": [
                        {
                            "to": [mobile],
                            "components": components,
                        }
                    ],
                },
            },
        }
        return await self._msg91_post(
            "/whatsapp/whatsapp-outbound-message/bulk/",
            json_body=payload,
        )

    async def send_visit_confirmations(
        self,
        *,
        agency_name: str,
        project_name: str,
        visit_time_display: str,
        prospect_name: str,
        prospect_phone: str,
        agent_name: str,
        agent_phone: str,
        calendar_link: str = "",
        manage_url: str = "",
        webhook_url: str = "",
        whatsapp_enabled: bool = True,
        sms_enabled: bool = True,
    ) -> ConfirmationReport:
        manage_suffix = f" Manage or reschedule: {manage_url}" if manage_url else ""
        prospect_msg = (
            f"Hi {prospect_name}, your site visit for {project_name} with {agency_name} "
            f"is confirmed for {visit_time_display}. Relationship Manager: {agent_name} ({agent_phone}).{manage_suffix}"
        )
        agent_msg = (
            f"New Qualified Site Visit ({agency_name}): {prospect_name} ({prospect_phone}) "
            f"booked {project_name} at {visit_time_display}. {calendar_link}"
        ).strip()

        prospect_fields = {
            "agency_name": agency_name,
            "project_name": project_name,
            "visit_time": visit_time_display,
            "prospect_name": prospect_name,
            "prospect_phone": prospect_phone,
            "agent_name": agent_name,
            "agent_phone": agent_phone,
            "calendar_link": calendar_link,
            "manage_url": manage_url,
            "manage_or_calendar": manage_url or calendar_link or "Confirmed",
            "message": prospect_msg,
        }
        agent_fields = {
            **prospect_fields,
            "calendar_or_manage": calendar_link or manage_url or "Booked",
            "message": agent_msg,
        }

        prospect_wa_vals = _select_template_values(
            prospect_fields,
            self._msg91_wa_visit_vars,
            [
                "prospect_name",
                "project_name",
                "agency_name",
                "visit_time",
                "agent_name",
                "agent_phone",
                "manage_or_calendar",
            ],
        )
        if self._msg91_wa_agent_template:
            agent_wa_template = self._msg91_wa_agent_template
            agent_wa_vals = _select_template_values(
                agent_fields,
                self._msg91_wa_agent_vars,
                [
                    "agency_name",
                    "prospect_name",
                    "prospect_phone",
                    "project_name",
                    "visit_time",
                    "calendar_or_manage",
                ],
            )
        elif self._msg91_wa_alert_template:
            agent_wa_template = self._msg91_wa_alert_template
            agent_wa_vals = [agent_msg]
        else:
            agent_wa_template = self._msg91_wa_visit_template
            agent_wa_vals = prospect_wa_vals

        prospect_sms_vars = _build_sms_vars(
            prospect_fields,
            [
                prospect_name,
                project_name,
                agency_name,
                visit_time_display,
                agent_name,
                agent_phone,
                manage_url or calendar_link,
            ],
        )
        agent_sms_vars = _build_sms_vars(
            agent_fields,
            [
                agency_name,
                prospect_name,
                prospect_phone,
                project_name,
                visit_time_display,
                calendar_link or manage_url,
            ],
        )

        report = ConfirmationReport()
        targets = [
            (
                "prospect",
                prospect_phone,
                prospect_msg,
                self._msg91_sms_template_id,
                prospect_sms_vars,
                self._msg91_wa_visit_template,
                prospect_wa_vals,
            ),
            (
                "agent",
                agent_phone,
                agent_msg,
                self._msg91_sms_agent_template_id or self._msg91_sms_template_id,
                agent_sms_vars,
                agent_wa_template,
                agent_wa_vals,
            ),
        ]

        for role, phone, message, sms_tpl, sms_vars, wa_tpl, wa_vals in targets:
            if not phone:
                continue

            if whatsapp_enabled:
                delivered = await self._dispatch_channel(
                    channel="whatsapp",
                    recipient=phone,
                    message=message,
                    wa_template_name=wa_tpl,
                    wa_body_values=wa_vals,
                )
                report.results.append(
                    DispatchResult(
                        channel="whatsapp",
                        recipient=phone,
                        delivered=delivered,
                        provider=self._provider,
                        detail=f"role={role}",
                    )
                )

            if sms_enabled:
                delivered = await self._dispatch_channel(
                    channel="sms",
                    recipient=phone,
                    message=message,
                    sms_template_id=sms_tpl,
                    sms_vars=sms_vars,
                )
                report.results.append(
                    DispatchResult(
                        channel="sms",
                        recipient=phone,
                        delivered=delivered,
                        provider=self._provider,
                        detail=f"role={role}",
                    )
                )

        if webhook_url:
            safe_webhook_url = validate_outbound_webhook_url(webhook_url)
            async with httpx.AsyncClient(timeout=self._timeout, follow_redirects=False) as client:
                resp = await client.post(
                    safe_webhook_url,
                    json={
                        "event": "site_visit.confirmed",
                        "agency_name": agency_name,
                        "project_name": project_name,
                        "visit_time": visit_time_display,
                        "prospect_name": prospect_name,
                        "prospect_phone": prospect_phone,
                        "agent_name": agent_name,
                        "agent_phone": agent_phone,
                        "calendar_link": calendar_link,
                    },
                )
                resp.raise_for_status()
            report.results.append(
                DispatchResult(
                    channel="webhook",
                    recipient=webhook_url,
                    delivered=True,
                    provider="webhook",
                )
            )

        return report

    async def send_system_alert(
        self,
        *,
        recipient_phone: str,
        message: str,
        whatsapp_enabled: bool = True,
        sms_enabled: bool = True,
    ) -> DispatchResult | None:
        """Send an operational billing, quota, or dunning alert over WhatsApp or SMS."""
        if not recipient_phone.strip() or not message.strip():
            return None
        if whatsapp_enabled:
            ok = await self._dispatch_channel(
                channel="whatsapp",
                recipient=recipient_phone,
                message=message,
                wa_template_name=self._msg91_wa_alert_template,
                wa_body_values=[message],
            )
            if ok or not sms_enabled:
                return DispatchResult(
                    channel="whatsapp",
                    recipient=recipient_phone,
                    delivered=ok,
                    provider=self._provider,
                    detail="system_alert",
                )
        if sms_enabled:
            ok = await self._dispatch_channel(
                channel="sms",
                recipient=recipient_phone,
                message=message,
                sms_template_id=self._msg91_sms_alert_template_id or self._msg91_sms_template_id,
                sms_vars={"VAR1": message, "var1": message, "message": message},
            )
            return DispatchResult(
                channel="sms",
                recipient=recipient_phone,
                delivered=ok,
                provider=self._provider,
                detail="system_alert",
            )
        return None

    def _record_dispatch_exception(self, channel: str, exc: Exception) -> Literal[False]:
        if isinstance(exc, httpx.HTTPStatusError):
            detail = exc.response.text[:300].strip() if exc.response is not None else str(exc)
            self.last_error = (
                f"{self._provider} HTTP {exc.response.status_code}: {detail}"
                if exc.response is not None
                else f"{self._provider} request failed"
            )
        else:
            self.last_error = f"{self._provider} dispatch failed: {type(exc).__name__}"
        logger.exception("Failed dispatching %s notification via %s", channel, self._provider)
        return False

    async def _dispatch_channel(
        self,
        *,
        channel: Literal["whatsapp", "sms"],
        recipient: str,
        message: str,
        sms_template_id: str = "",
        sms_vars: dict[str, str] | None = None,
        wa_template_name: str = "",
        wa_body_values: list[str] | None = None,
    ) -> bool:
        self.last_error = ""
        if self._provider == "dry_run":
            self.sent_messages.append(
                {"channel": channel, "recipient": recipient, "message": message}
            )
            redacted = re.sub(r"\b\d{4,8}\b", "<REDACTED_OTP>", message)
            logger.info("[DRY-RUN %s] -> %s: %s", channel.upper(), recipient, redacted)
            return True

        try:
            if self._provider == "twilio":
                if channel == "whatsapp":
                    to_addr = (
                        recipient
                        if recipient.startswith("whatsapp:")
                        else f"whatsapp:{recipient}"
                    )
                    from_addr = (
                        self._twilio_wa_from
                        if self._twilio_wa_from.startswith("whatsapp:")
                        else f"whatsapp:{self._twilio_wa_from}"
                    )
                    ok = await self._send_twilio(
                        to_number=to_addr, from_number=from_addr, body=message
                    )
                    if not ok and not self.last_error:
                        self.last_error = "Twilio WhatsApp credentials or TWILIO_WHATSAPP_FROM are missing."
                    return ok
                ok = await self._send_twilio(
                    to_number=recipient,
                    from_number=self._twilio_sms_from,
                    body=message,
                )
                if not ok and not self.last_error:
                    self.last_error = "Twilio SMS credentials or TWILIO_SMS_FROM are missing."
                return ok

            if self._provider == "gupshup" and channel == "whatsapp":
                ok = await self._send_gupshup_whatsapp(
                    to_number=recipient, body=message
                )
                if not ok and not self.last_error:
                    self.last_error = "Gupshup API key, app name, or source number is missing."
                return ok

            if self._provider == "plivo" and channel == "sms":
                return await self._send_plivo_sms(
                    to_number=recipient,
                    from_number=self._plivo_sms_from,
                    body=message,
                )

            if self._provider == "msg91":
                if channel == "whatsapp":
                    return await self._send_msg91_whatsapp_template(
                        to_number=recipient,
                        template_name=wa_template_name or self._msg91_wa_visit_template,
                        body_values=wa_body_values if wa_body_values is not None else [message],
                    )
                return await self._send_msg91_sms(
                    to_number=recipient,
                    template_id=sms_template_id or self._msg91_sms_template_id,
                    variables=sms_vars
                    if sms_vars is not None
                    else {"VAR1": message, "var1": message, "message": message},
                )
        except (httpx.HTTPError, OSError, ValueError, RuntimeError) as exc:
            return self._record_dispatch_exception(channel, exc)

        self.last_error = f"Unsupported or unconfigured {channel} provider: {self._provider}"
        logger.warning(
            "Unsupported or unconfigured %s provider: %s", channel, self._provider
        )
        return False

    async def send_otp(self, *, to_phone: str, otp: str) -> bool:
        """Dispatch a mobile verification OTP over MSG91, Plivo, Twilio, or Gupshup."""
        msg = f"Your iReceptionist verification code is {otp}. It expires in 10 minutes."
        if self._provider == "msg91":
            self.last_error = ""
            if not self._msg91_auth_key:
                self.last_error = "MSG91 auth key (MSG91_AUTH_KEY) is missing."
                return False
            try:
                if self._msg91_otp_template_id:
                    return await self._send_msg91_otp(to_number=to_phone, otp=otp)
                if self._msg91_wa_number and self._msg91_wa_otp_template:
                    button_components = (
                        {"button_1": {"subtype": "url", "type": "text", "value": otp}}
                        if self._msg91_wa_otp_copy_button
                        else None
                    )
                    return await self._send_msg91_whatsapp_template(
                        to_number=to_phone,
                        template_name=self._msg91_wa_otp_template,
                        body_values=[otp],
                        button_components=button_components,
                    )
                self.last_error = (
                    "MSG91_OTP_TEMPLATE_ID (or MSG91_WHATSAPP_INTEGRATED_NUMBER + "
                    "MSG91_WHATSAPP_OTP_TEMPLATE) is missing."
                )
                return False
            except (httpx.HTTPError, OSError, ValueError, RuntimeError) as exc:
                return self._record_dispatch_exception("otp", exc)
        if self._provider == "gupshup":
            return await self._dispatch_channel(channel="whatsapp", recipient=to_phone, message=msg)
        if self._provider == "plivo":
            return await self._dispatch_channel(channel="sms", recipient=to_phone, message=msg)
        if self._provider == "twilio":
            if self._twilio_sms_from.strip() and await self._dispatch_channel(
                channel="sms", recipient=to_phone, message=msg
            ):
                return True
            if self._twilio_wa_from.strip():
                return await self._dispatch_channel(channel="whatsapp", recipient=to_phone, message=msg)
            self.last_error = "Twilio SMS and WhatsApp sender numbers are not configured."
            return False
        return await self._dispatch_channel(channel="sms", recipient=to_phone, message=msg)
