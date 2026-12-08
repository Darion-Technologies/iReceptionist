"""WhatsApp and SMS confirmation dispatchers (Twilio, Gupshup, custom webhook, or dry-run)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Literal

import httpx

logger = logging.getLogger(__name__)
MessagingProvider = Literal["dry_run", "twilio", "gupshup", "webhook"]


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
        self._timeout = timeout_seconds
        self.sent_messages: list[dict[str, str]] = []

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

        report = ConfirmationReport()
        targets = [
            ("prospect", prospect_phone, prospect_msg),
            ("agent", agent_phone, agent_msg),
        ]

        for role, phone, message in targets:
            if not phone:
                continue

            if whatsapp_enabled:
                delivered = await self._dispatch_channel(
                    channel="whatsapp",
                    recipient=phone,
                    message=message,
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
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(
                    webhook_url,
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
                channel="whatsapp", recipient=recipient_phone, message=message
            )
            return DispatchResult(
                channel="whatsapp",
                recipient=recipient_phone,
                delivered=ok,
                provider=self._provider,
                detail="system_alert",
            )
        if sms_enabled:
            ok = await self._dispatch_channel(
                channel="sms", recipient=recipient_phone, message=message
            )
            return DispatchResult(
                channel="sms",
                recipient=recipient_phone,
                delivered=ok,
                provider=self._provider,
                detail="system_alert",
            )
        return None

    async def _dispatch_channel(
        self,
        *,
        channel: Literal["whatsapp", "sms"],
        recipient: str,
        message: str,
    ) -> bool:
        if self._provider == "dry_run":
            self.sent_messages.append(
                {"channel": channel, "recipient": recipient, "message": message}
            )
            logger.info("[DRY-RUN %s] -> %s: %s", channel.upper(), recipient, message)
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
                    return await self._send_twilio(
                        to_number=to_addr, from_number=from_addr, body=message
                    )
                return await self._send_twilio(
                    to_number=recipient,
                    from_number=self._twilio_sms_from,
                    body=message,
                )

            if self._provider == "gupshup" and channel == "whatsapp":
                return await self._send_gupshup_whatsapp(
                    to_number=recipient, body=message
                )
        except Exception:
            logger.exception(
                "Failed dispatching %s notification via %s", channel, self._provider
            )
            return False

        logger.warning(
            "Unsupported or unconfigured %s provider: %s", channel, self._provider
        )
        return False

    async def send_otp(self, *, to_phone: str, otp: str) -> bool:
        """Dispatch a mobile verification OTP over SMS with WhatsApp fallback."""
        msg = f"Your iReceptionist verification code is {otp}. It expires in 10 minutes."
        if self._provider == "gupshup":
            return await self._dispatch_channel(channel="whatsapp", recipient=to_phone, message=msg)
        if self._provider == "twilio":
            if self._twilio_sms_from.strip() and await self._dispatch_channel(
                channel="sms", recipient=to_phone, message=msg
            ):
                return True
            if self._twilio_wa_from.strip():
                return await self._dispatch_channel(channel="whatsapp", recipient=to_phone, message=msg)
            return False
        return await self._dispatch_channel(channel="sms", recipient=to_phone, message=msg)
