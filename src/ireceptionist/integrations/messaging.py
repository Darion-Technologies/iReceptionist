"""WhatsApp and SMS confirmation dispatchers (Twilio, Gupshup, Plivo, custom webhook, or dry-run)."""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import re
import socket
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

import httpx

if TYPE_CHECKING:
    from ireceptionist.integrations.whatsapp_storage import WhatsAppStorage
    from ireceptionist.settings import AppSettings

logger = logging.getLogger(__name__)
MessagingProvider = Literal["dry_run", "twilio", "gupshup", "plivo", "msg91", "meta_cloud", "webhook"]
_MSG91_BASE_URL = "https://control.msg91.com/api/v5"
_META_GRAPH_BASE_URL = "https://graph.facebook.com/v21.0"
_BLOCKED_WEBHOOK_HOSTS = {"localhost", "metadata.google.internal"}
_REAL_ASYNC_CLIENT = httpx.AsyncClient
_SHARED_HTTP_CLIENTS: dict[float, httpx.AsyncClient] = {}


def _get_shared_http_client(timeout: float) -> httpx.AsyncClient:
    """Reuse a keep-alive AsyncClient per timeout in production; respect test monkeypatches."""
    if httpx.AsyncClient is not _REAL_ASYNC_CLIENT:
        return httpx.AsyncClient(timeout=timeout)
    client = _SHARED_HTTP_CLIENTS.get(timeout)
    if client is None or getattr(client, "is_closed", True):
        client = _REAL_ASYNC_CLIENT(
            timeout=timeout,
            limits=httpx.Limits(max_keepalive_connections=20, max_connections=50),
        )
        _SHARED_HTTP_CLIENTS[timeout] = client
    return client


def _resolve_outbound_webhook(url: str) -> tuple[httpx.URL, str]:
    try:
        target = httpx.URL(url)
    except httpx.InvalidURL as exc:
        raise ValueError("Invalid notification webhook URL.") from exc
    if target.scheme != "https":
        raise ValueError("Notification webhook URL must use https://.")
    host = target.raw_host.decode("ascii")
    domain = host.rstrip(".")
    if (
        not domain
        or domain in _BLOCKED_WEBHOOK_HOSTS
        or domain.endswith((".local", ".internal"))
        or target.userinfo
        or "%" in host
    ):
        raise ValueError("Notification webhook URL host is not permitted.")
    try:
        ip_obj = ipaddress.ip_address(host)
        ips = [ip_obj]
    except ValueError:
        try:
            addr_info = socket.getaddrinfo(host, target.port or 443, type=socket.SOCK_STREAM)
            ips = [ipaddress.ip_address(item[4][0]) for item in addr_info]
        except OSError as exc:
            raise ValueError("Notification webhook host could not be resolved.") from exc
    if not ips:
        raise ValueError("Notification webhook host could not be resolved.")
    for ip_val in ips:
        if (
            not ip_val.is_global
            or ip_val.is_loopback
            or ip_val.is_link_local
            or ip_val.is_multicast
            or ip_val.is_reserved
            or ip_val.is_unspecified
        ):
            raise ValueError("Notification webhook URL cannot target private or internal IP addresses.")
    return target, str(ips[0])


def validate_outbound_webhook_url(url: str) -> str:
    raw = (url or "").strip()
    if raw:
        _resolve_outbound_webhook(raw)
    return raw


async def post_outbound_webhook(url: str, *, timeout: float, payload: dict[str, Any]) -> httpx.Response:
    target, address = await asyncio.to_thread(_resolve_outbound_webhook, url.strip())
    # Connect to the checked IP while verifying TLS and routing HTTP for the original host.
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False, trust_env=False) as client:
        request = client.build_request(
            "POST",
            target.copy_with(host=address),
            headers={"Host": target.netloc.decode("ascii")},
            extensions={"sni_hostname": target.raw_host.decode("ascii").rstrip(".")},
            json=payload,
        )
        response = await client.send(request, stream=True)
        await response.aclose()
        return response


def visit_reference(booking_id: str) -> str:
    """Short human-readable visit ID (e.g. VIS-1A2B3C4D) derived from the booking UUID."""
    compact = re.sub(r"[^0-9A-Za-z]", "", booking_id or "")[:8].upper()
    return f"VIS-{compact}" if compact else ""


def visit_status_label(status: str) -> str:
    """Prospect-facing wording for a booking confirmation status."""
    return {
        "confirmed": "Confirmed",
        "rescheduled": "Rescheduled",
        "completed": "Completed",
        "cancelled": "Cancelled",
        "reconciliation_required": "Received, awaiting calendar confirmation",
        "synchronization_pending": "Received, awaiting calendar confirmation",
    }.get(status, "Confirmed")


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


def _sanitize_wa_text(value: str, *, max_len: int = 200) -> str:
    """Strip newlines/tabs prohibited in Meta template parameters and cap length."""
    cleaned = re.sub(r"[\r\n\t]+", " ", (value or "")).strip()
    cleaned = re.sub(r" {2,}", " ", cleaned)
    return (cleaned[:max_len] or "-")


def _build_meta_body_parameters(values: list[str]) -> list[dict[str, str]]:
    """Build Meta Cloud API ordered template body parameter objects."""
    return [
        {"type": "text", "text": _sanitize_wa_text(val)}
        for val in values
    ]


def _build_sms_vars(fields: dict[str, str], positional_values: list[str]) -> dict[str, str]:
    """Combine named visit fields with DLT-safe positional `VAR1..VARn` / `var1..varn` keys for MSG91 Flow."""
    merged = dict(fields)
    for idx, val in enumerate(positional_values, start=1):
        raw = str(val or "").strip()
        # Keep URLs intact when passed as trailing var; cap standard text vars at 30 chars for India DLT.
        safe = raw if raw.startswith("http") else raw[:30]
        merged[f"VAR{idx}"] = safe
        merged[f"var{idx}"] = safe
    return merged


@dataclass
class DispatchResult:
    channel: Literal["whatsapp", "sms", "webhook"]
    recipient: str
    delivered: bool
    provider: str
    detail: str = ""

    def __bool__(self) -> bool:
        return self.delivered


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
        msg91_whatsapp_brochure_template: str = "",
        msg91_whatsapp_brochure_url: str = "",
        msg91_whatsapp_brochure_filename: str = "brochure.pdf",
        msg91_whatsapp_otp_template: str = "",
        msg91_whatsapp_otp_copy_button: bool = False,
        msg91_whatsapp_language_code: str = "en",
        msg91_whatsapp_visit_vars: str = "",
        msg91_whatsapp_agent_vars: str = "",
        meta_whatsapp_phone_number_id: str = "",
        meta_whatsapp_access_token: str = "",
        meta_whatsapp_visit_template: str = "irecep_visit_confirmed",
        meta_whatsapp_agent_template: str = "irecep_agent_alert",
        meta_whatsapp_alert_template: str = "irecep_system_alert",
        meta_whatsapp_otp_template: str = "irecep_otp_auth",
        meta_whatsapp_language_code: str = "en",
        otp_channel_order: str = "whatsapp,sms",
        whatsapp_shared_daily_cap: int = 250,
        client_id: str = "",
        whatsapp_store: WhatsAppStorage | None = None,
        is_platform_shared: bool = True,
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
        self._msg91_wa_brochure_template = msg91_whatsapp_brochure_template.strip()
        self._msg91_wa_brochure_url = msg91_whatsapp_brochure_url.strip()
        self._msg91_wa_brochure_filename = msg91_whatsapp_brochure_filename.strip() or "brochure.pdf"
        self._msg91_wa_otp_template = msg91_whatsapp_otp_template.strip()
        self._msg91_wa_otp_copy_button = bool(msg91_whatsapp_otp_copy_button)
        self._msg91_wa_lang = msg91_whatsapp_language_code.strip() or "en"
        self._msg91_wa_visit_vars = msg91_whatsapp_visit_vars.strip()
        self._msg91_wa_agent_vars = msg91_whatsapp_agent_vars.strip()
        self._meta_phone_number_id = meta_whatsapp_phone_number_id.strip()
        self._meta_access_token = meta_whatsapp_access_token.strip()
        self._meta_visit_template = meta_whatsapp_visit_template.strip() or "irecep_visit_confirmed"
        self._meta_agent_template = meta_whatsapp_agent_template.strip() or "irecep_agent_alert"
        self._meta_alert_template = meta_whatsapp_alert_template.strip() or "irecep_system_alert"
        self._meta_otp_template = meta_whatsapp_otp_template.strip() or "irecep_otp_auth"
        self._meta_lang = meta_whatsapp_language_code.strip() or "en"
        self._otp_channel_order = [
            c.strip().lower() for c in (otp_channel_order or "whatsapp,sms").split(",") if c.strip()
        ] or ["whatsapp", "sms"]
        self._shared_daily_cap = max(1, int(whatsapp_shared_daily_cap))
        self._client_id = client_id.strip()
        self._whatsapp_store = whatsapp_store
        self._is_platform_shared = bool(is_platform_shared)
        self._timeout = timeout_seconds
        self.last_error: str = ""
        self.last_channel: str = ""
        self._last_provider_msg_id: str = ""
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
            msg91_whatsapp_brochure_template=settings.msg91_whatsapp_brochure_template,
            msg91_whatsapp_brochure_url=settings.msg91_whatsapp_brochure_url,
            msg91_whatsapp_brochure_filename=settings.msg91_whatsapp_brochure_filename,
            msg91_whatsapp_otp_template=settings.msg91_whatsapp_otp_template,
            msg91_whatsapp_otp_copy_button=settings.msg91_whatsapp_otp_copy_button,
            msg91_whatsapp_language_code=settings.msg91_whatsapp_language_code,
            msg91_whatsapp_visit_vars=settings.msg91_whatsapp_visit_vars,
            msg91_whatsapp_agent_vars=settings.msg91_whatsapp_agent_vars,
            meta_whatsapp_phone_number_id=settings.meta_whatsapp_phone_number_id,
            meta_whatsapp_access_token=settings.meta_whatsapp_access_token,
            meta_whatsapp_visit_template=settings.meta_whatsapp_visit_template,
            meta_whatsapp_agent_template=settings.meta_whatsapp_agent_template,
            meta_whatsapp_alert_template=settings.meta_whatsapp_alert_template,
            meta_whatsapp_otp_template=settings.meta_whatsapp_otp_template,
            meta_whatsapp_language_code=settings.meta_whatsapp_language_code,
            otp_channel_order=settings.otp_channel_order,
            whatsapp_shared_daily_cap=settings.whatsapp_shared_daily_cap,
        )

    @classmethod
    def for_tenant(
        cls,
        client_id: str,
        settings: AppSettings,
        *,
        whatsapp_store: WhatsAppStorage | None = None,
        provider: str | None = None,
    ) -> MessagingDispatcher:
        """Build a tenant-scoped dispatcher using tenant BYO WABA credentials or platform shared defaults."""
        dispatcher = cls.from_settings(settings, provider=provider)
        dispatcher._client_id = client_id.strip()
        dispatcher._whatsapp_store = whatsapp_store
        if whatsapp_store is None or not client_id.strip():
            return dispatcher

        channel = whatsapp_store.get_channel(client_id)
        if channel is None or channel.mode == "platform_shared" or channel.status == "disabled":
            return dispatcher

        if channel.mode == "meta_cloud" and channel.phone_number_id and channel.access_token_enc:
            from ireceptionist.integrations.crypto import (
                CredentialEncryptionError,
                decrypt_secret,
            )

            enc_key = settings.credential_encryption_key.strip() or settings.auth_session_secret.strip()
            try:
                token = decrypt_secret(channel.access_token_enc, enc_key)
            except CredentialEncryptionError:
                logger.warning("Failed decrypting tenant WhatsApp token for %s; falling back to platform", client_id)
                return dispatcher
            dispatcher._provider = "meta_cloud"
            dispatcher._meta_phone_number_id = channel.phone_number_id
            dispatcher._meta_access_token = token
            dispatcher._is_platform_shared = False
            tmap = channel.template_map or {}
            if tmap.get("visit_confirm"):
                dispatcher._meta_visit_template = tmap["visit_confirm"]
            if tmap.get("agent_alert"):
                dispatcher._meta_agent_template = tmap["agent_alert"]
            if tmap.get("system_alert"):
                dispatcher._meta_alert_template = tmap["system_alert"]
            if tmap.get("otp_auth"):
                dispatcher._meta_otp_template = tmap["otp_auth"]
        elif channel.mode == "msg91_dedicated" and channel.msg91_integrated_number:
            dispatcher._provider = "msg91"
            dispatcher._msg91_wa_number = channel.msg91_integrated_number
            dispatcher._is_platform_shared = False
            tmap = channel.template_map or {}
            if tmap.get("visit_confirm"):
                dispatcher._msg91_wa_visit_template = tmap["visit_confirm"]
            if tmap.get("agent_alert"):
                dispatcher._msg91_wa_agent_template = tmap["agent_alert"]
            if tmap.get("system_alert"):
                dispatcher._msg91_wa_alert_template = tmap["system_alert"]
        return dispatcher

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
        client = _get_shared_http_client(self._timeout)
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
        header_components: dict[str, dict[str, str]] | None = None,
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
        components: dict[str, dict[str, str]] = {}
        if header_components:
            components.update(header_components)
        components.update(_build_wa_body_components(body_values))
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

    async def _send_meta_whatsapp_template(
        self,
        *,
        to_number: str,
        template_name: str,
        body_values: list[str],
        copy_otp_button_code: str = "",
    ) -> bool:
        if not (self._meta_phone_number_id and self._meta_access_token and template_name):
            self.last_error = (
                "Meta WhatsApp Phone Number ID, Access Token, or template name is missing."
            )
            return False
        mobile = _msg91_mobile(to_number)
        if not mobile:
            self.last_error = "Invalid recipient phone number for Meta WhatsApp."
            return False
        components: list[dict[str, Any]] = []
        if body_values:
            components.append(
                {
                    "type": "body",
                    "parameters": _build_meta_body_parameters(body_values),
                }
            )
        if copy_otp_button_code:
            components.append(
                {
                    "type": "button",
                    "sub_type": "url",
                    "index": "0",
                    "parameters": [{"type": "text", "text": copy_otp_button_code}],
                }
            )
        payload: dict[str, Any] = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": mobile,
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": self._meta_lang},
                "components": components,
            },
        }
        client = _get_shared_http_client(self._timeout)
        resp = await client.post(
            f"{_META_GRAPH_BASE_URL}/{self._meta_phone_number_id}/messages",
            headers={
                "Authorization": f"Bearer {self._meta_access_token}",
                "Content-Type": "application/json",
            },
            json=payload,
        )
        if resp.status_code >= 400:
            try:
                err_obj = resp.json().get("error") or {}
                err_msg = err_obj.get("message") or resp.text[:300]
            except ValueError:
                err_msg = resp.text[:300]
            self.last_error = f"meta_cloud HTTP {resp.status_code}: {err_msg}"
            return False
        try:
            data = resp.json()
            msgs = data.get("messages") or []
            if msgs and isinstance(msgs[0], dict):
                self._last_provider_msg_id = str(msgs[0].get("id") or "")
        except ValueError:
            pass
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
        booking_id: str = "",
        confirmation_status: str = "confirmed",
    ) -> ConfirmationReport:
        visit_id = visit_reference(booking_id)
        status_text = visit_status_label(confirmation_status)
        id_suffix = f" Visit ID: {visit_id}." if visit_id else ""
        manage_suffix = f" Manage or reschedule: {manage_url}" if manage_url else ""
        is_confirmed = confirmation_status in {"confirmed", "rescheduled", "completed"}
        state_phrase = (
            f"is {status_text.lower()} for {visit_time_display}"
            if is_confirmed
            else f"was received for {visit_time_display} and is awaiting final confirmation"
        )
        prospect_msg = (
            f"Hi {prospect_name}, your site visit for {project_name} with {agency_name} "
            f"{state_phrase}.{id_suffix} Relationship Manager: {agent_name} ({agent_phone}).{manage_suffix}"
        )
        agent_msg = (
            f"New Site Visit ({agency_name}, {status_text}{', ' + visit_id if visit_id else ''}): "
            f"{prospect_name} ({prospect_phone}) booked {project_name} at {visit_time_display}. {calendar_link}"
        ).strip()
        id_prefix = f"ID {visit_id} · " if visit_id else ""

        prospect_fields = {
            "visit_id": visit_id,
            "visit_status": status_text,
            "booking_id": booking_id,
            "agency_name": agency_name,
            "project_name": project_name,
            "visit_time": visit_time_display,
            "prospect_name": prospect_name,
            "prospect_phone": prospect_phone,
            "agent_name": agent_name,
            "agent_phone": agent_phone,
            "calendar_link": calendar_link,
            "manage_url": manage_url,
            "manage_or_calendar": f"{id_prefix}{manage_url or calendar_link or status_text}",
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
                tpl_name = wa_tpl
                if self._provider == "meta_cloud":
                    tpl_name = (
                        self._meta_visit_template
                        if role == "prospect"
                        else (self._meta_agent_template if wa_tpl == self._msg91_wa_agent_template or not wa_tpl else wa_tpl)
                    )
                delivered = await self._dispatch_channel(
                    channel="whatsapp",
                    recipient=phone,
                    message=message,
                    purpose="visit_confirm" if role == "prospect" else "agent_alert",
                    wa_template_name=tpl_name,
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
                    purpose="visit_confirm" if role == "prospect" else "agent_alert",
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
            resp = await post_outbound_webhook(
                webhook_url,
                timeout=self._timeout,
                payload={
                    "event": (
                        "site_visit.confirmed" if is_confirmed else "site_visit.pending_confirmation"
                    ),
                    "visit_id": visit_id,
                    "booking_id": booking_id,
                    "confirmation_status": confirmation_status,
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

    async def send_brochure_message(
        self,
        *,
        prospect_name: str,
        prospect_phone: str,
        listing_details: str,
        brochure_url: str = "",
        brochure_filename: str = "",
        template_name: str = "",
        booking_id: str = "",
        confirmation_status: str = "",
        visit_time_display: str = "",
        whatsapp_enabled: bool = True,
    ) -> DispatchResult | None:
        """Send a post-call WhatsApp brochure document with visit status and ID."""
        if not whatsapp_enabled or not prospect_phone.strip():
            return None
        doc_url = (brochure_url or self._msg91_wa_brochure_url).strip()
        tpl_name = (template_name or self._msg91_wa_brochure_template).strip()
        filename = (brochure_filename or self._msg91_wa_brochure_filename or "brochure.pdf").strip()
        if not doc_url:
            self.last_error = "Brochure PDF URL (MSG91_WHATSAPP_BROCHURE_URL) is missing."
            return None
        if visit_time_display.strip():
            parts = [visit_status_label(confirmation_status or "confirmed")]
            visit_id = visit_reference(booking_id)
            if visit_id:
                parts.append(f"ID {visit_id}")
            parts.append(visit_time_display.strip())
            visit_text = " · ".join(parts)
        else:
            visit_text = "No visit booked"
        name_text = _sanitize_wa_text(prospect_name or "there", max_len=120)
        details_text = _sanitize_wa_text(listing_details or "Your enquiry", max_len=300)
        body_values = [name_text, _sanitize_wa_text(visit_text, max_len=200), details_text]
        message = (
            f"Hi {name_text}, thanks for speaking with us. "
            f"Your site visit: {visit_text}. Your enquiry: {details_text}. "
            f"Brochure: {doc_url}"
        )
        header_components = {
            "header_1": {
                "type": "document",
                "value": doc_url,
                "filename": filename,
            }
        }
        delivered = await self._dispatch_channel(
            channel="whatsapp",
            recipient=prospect_phone.strip(),
            message=message,
            purpose="post_call_brochure",
            wa_template_name=tpl_name,
            wa_body_values=body_values,
            wa_header_components=header_components,
        )
        return DispatchResult(
            channel="whatsapp",
            recipient=prospect_phone.strip(),
            delivered=delivered,
            provider=self._provider,
            detail="post_call_brochure",
        )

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
                purpose="system_alert",
                wa_template_name=(
                    self._meta_alert_template
                    if self._provider == "meta_cloud"
                    else self._msg91_wa_alert_template
                ),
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
                purpose="system_alert",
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
        purpose: str = "visit_confirm",
        sms_template_id: str = "",
        sms_vars: dict[str, str] | None = None,
        wa_template_name: str = "",
        wa_body_values: list[str] | None = None,
        wa_header_components: dict[str, dict[str, str]] | None = None,
    ) -> bool:
        self.last_error = ""
        self._last_provider_msg_id = ""

        # Enforce opt-out & shared WABA daily safety cap for non-OTP tenant messages
        if self._whatsapp_store is not None and self._client_id and purpose != "otp":
            if self._whatsapp_store.is_opted_out(self._client_id, recipient, channel=channel):
                self.last_error = "Recipient opted out of notifications."
                self._whatsapp_store.record_message_log(
                    client_id=self._client_id,
                    channel=channel,
                    purpose=purpose,
                    recipient_phone=recipient,
                    provider=self._provider,
                    status="skipped_opt_out",
                    error_detail=self.last_error,
                )
                return False
            if self._is_platform_shared and channel == "whatsapp":
                sent_today = self._whatsapp_store.count_recent_messages(self._client_id, hours=24)
                if sent_today >= self._shared_daily_cap:
                    self.last_error = f"Shared WhatsApp daily cap ({self._shared_daily_cap}) reached."
                    self._whatsapp_store.record_message_log(
                        client_id=self._client_id,
                        channel=channel,
                        purpose=purpose,
                        recipient_phone=recipient,
                        provider=self._provider,
                        status="failed",
                        error_detail=self.last_error,
                    )
                    return False

        def _log_result(ok: bool) -> bool:
            if self._whatsapp_store is not None and self._client_id:
                self._whatsapp_store.record_message_log(
                    client_id=self._client_id,
                    channel=channel,
                    purpose=purpose,
                    recipient_phone=recipient,
                    provider=self._provider,
                    status="sent" if ok else "failed",
                    provider_message_id=self._last_provider_msg_id,
                    error_detail="" if ok else self.last_error,
                )
            return ok

        if self._provider == "dry_run":
            self.sent_messages.append(
                {"channel": channel, "recipient": recipient, "message": message}
            )
            redacted = re.sub(r"\b\d{4,8}\b", "<REDACTED_OTP>", message)
            logger.info("[DRY-RUN %s] -> %s: %s", channel.upper(), recipient, redacted)
            return _log_result(True)

        try:
            if self._provider == "meta_cloud" and channel == "whatsapp":
                ok = await self._send_meta_whatsapp_template(
                    to_number=recipient,
                    template_name=wa_template_name or self._meta_visit_template,
                    body_values=wa_body_values if wa_body_values is not None else [message],
                )
                return _log_result(ok)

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
                    return _log_result(ok)
                ok = await self._send_twilio(
                    to_number=recipient,
                    from_number=self._twilio_sms_from,
                    body=message,
                )
                if not ok and not self.last_error:
                    self.last_error = "Twilio SMS credentials or TWILIO_SMS_FROM are missing."
                return _log_result(ok)

            if self._provider == "gupshup" and channel == "whatsapp":
                ok = await self._send_gupshup_whatsapp(
                    to_number=recipient, body=message
                )
                if not ok and not self.last_error:
                    self.last_error = "Gupshup API key, app name, or source number is missing."
                return _log_result(ok)

            if self._provider == "plivo" and channel == "sms":
                return _log_result(
                    await self._send_plivo_sms(
                        to_number=recipient,
                        from_number=self._plivo_sms_from,
                        body=message,
                    )
                )

            if self._provider == "msg91":
                if channel == "whatsapp":
                    return _log_result(
                        await self._send_msg91_whatsapp_template(
                            to_number=recipient,
                            template_name=wa_template_name or self._msg91_wa_visit_template,
                            body_values=wa_body_values if wa_body_values is not None else [message],
                            header_components=wa_header_components,
                        )
                    )
                return _log_result(
                    await self._send_msg91_sms(
                        to_number=recipient,
                        template_id=sms_template_id or self._msg91_sms_template_id,
                        variables=sms_vars
                        if sms_vars is not None
                        else {"VAR1": message[:30], "var1": message[:30], "message": message[:120]},
                    )
                )
        except (httpx.HTTPError, OSError, ValueError, RuntimeError) as exc:
            # A lost response can mean the provider already accepted this alert.
            if purpose == "system_alert" and isinstance(exc, (TimeoutError, httpx.TransportError)):
                raise
            return _log_result(self._record_dispatch_exception(channel, exc))

        self.last_error = f"Unsupported or unconfigured {channel} provider: {self._provider}"
        logger.warning(
            "Unsupported or unconfigured %s provider: %s", channel, self._provider
        )
        return _log_result(False)

    async def _try_whatsapp_otp(self, *, to_phone: str, otp: str) -> bool:
        if self._provider == "meta_cloud" or (
            self._meta_phone_number_id and self._meta_access_token and self._provider != "msg91"
        ):
            return await self._send_meta_whatsapp_template(
                to_number=to_phone,
                template_name=self._meta_otp_template,
                body_values=[otp],
                copy_otp_button_code=otp,
            )
        if self._msg91_auth_key and self._msg91_wa_number and self._msg91_wa_otp_template:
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
        return False

    async def _try_sms_otp(self, *, to_phone: str, otp: str, msg: str) -> bool:
        if self._msg91_auth_key and self._msg91_otp_template_id:
            return await self._send_msg91_otp(to_number=to_phone, otp=otp)
        if self._provider == "plivo" or (self._plivo_auth_id and self._plivo_auth_token and self._plivo_sms_from):
            return await self._send_plivo_sms(
                to_number=to_phone, from_number=self._plivo_sms_from, body=msg
            )
        if self._twilio_sid and self._twilio_token and self._twilio_sms_from:
            return await self._send_twilio(
                to_number=to_phone, from_number=self._twilio_sms_from, body=msg
            )
        return False

    async def send_otp(self, *, to_phone: str, otp: str) -> bool:
        """Dispatch a mobile verification OTP with configurable WhatsApp <-> SMS failover."""
        msg = f"Your iReceptionist verification code is {otp}. It expires in 10 minutes."
        self.last_channel = ""
        self.last_error = ""

        if self._provider == "dry_run":
            self.last_channel = "sms"
            return await self._dispatch_channel(channel="sms", recipient=to_phone, message=msg, purpose="otp")

        if self._provider == "meta_cloud":
            for ch in self._otp_channel_order:
                try:
                    if ch == "whatsapp" and await self._try_whatsapp_otp(to_phone=to_phone, otp=otp):
                        self.last_channel = "whatsapp"
                        return True
                    if ch == "sms" and await self._try_sms_otp(to_phone=to_phone, otp=otp, msg=msg):
                        self.last_channel = "sms"
                        return True
                except (httpx.HTTPError, OSError, ValueError, RuntimeError) as exc:
                    self._record_dispatch_exception("otp", exc)
            if not self.last_error:
                self.last_error = "Meta WhatsApp OTP and SMS OTP fallback are not configured."
            return False

        if self._provider == "msg91":
            if not self._msg91_auth_key:
                self.last_error = "MSG91 auth key (MSG91_AUTH_KEY) is missing."
                return False
            try:
                if self._msg91_otp_template_id:
                    if await self._send_msg91_otp(to_number=to_phone, otp=otp):
                        self.last_channel = "sms"
                        return True
                    # Automatic WhatsApp fallback if SMS OTP failed and WhatsApp OTP is configured
                    if (
                        self._msg91_wa_number
                        and self._msg91_wa_otp_template
                        and await self._try_whatsapp_otp(to_phone=to_phone, otp=otp)
                    ):
                        self.last_channel = "whatsapp"
                        return True
                    return False
                if self._msg91_wa_number and self._msg91_wa_otp_template:
                    if await self._try_whatsapp_otp(to_phone=to_phone, otp=otp):
                        self.last_channel = "whatsapp"
                        return True
                    return False
                self.last_error = (
                    "MSG91_OTP_TEMPLATE_ID (or MSG91_WHATSAPP_INTEGRATED_NUMBER + "
                    "MSG91_WHATSAPP_OTP_TEMPLATE) is missing."
                )
                return False
            except (httpx.HTTPError, OSError, ValueError, RuntimeError) as exc:
                return self._record_dispatch_exception("otp", exc)
        if self._provider == "gupshup":
            self.last_channel = "whatsapp"
            return await self._dispatch_channel(channel="whatsapp", recipient=to_phone, message=msg, purpose="otp")
        if self._provider == "plivo":
            self.last_channel = "sms"
            return await self._dispatch_channel(channel="sms", recipient=to_phone, message=msg, purpose="otp")
        if self._provider == "twilio":
            if self._twilio_sms_from.strip() and await self._dispatch_channel(
                channel="sms", recipient=to_phone, message=msg, purpose="otp"
            ):
                self.last_channel = "sms"
                return True
            if self._twilio_wa_from.strip():
                self.last_channel = "whatsapp"
                return await self._dispatch_channel(channel="whatsapp", recipient=to_phone, message=msg, purpose="otp")
            self.last_error = "Twilio SMS and WhatsApp sender numbers are not configured."
            return False
        self.last_channel = "sms"
        return await self._dispatch_channel(channel="sms", recipient=to_phone, message=msg, purpose="otp")
