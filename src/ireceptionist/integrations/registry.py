"""Canonical API integrations registry, secret-safe inspector, env persistence, and health probes."""

from __future__ import annotations

import asyncio
import base64
import os
import smtplib
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

import httpx

from ireceptionist.config import ClientConfig
from ireceptionist.integrations.cashfree_client import (
    is_cashfree_configured,
    is_direct_upi_configured,
)
from ireceptionist.integrations.pg_pool import check_pg_health
from ireceptionist.settings import AppSettings, get_settings

_ALLOWED_ENUMS: dict[str, set[str]] = {
    "STT_PROVIDER": {"deepgram", "groq", "sarvam"},
    "LLM_PROVIDER": {"groq", "openai", "sarvam"},
    "TTS_PROVIDER": {"sarvam", "cartesia", "elevenlabs", "deepgram"},
    "TELEPHONY_PROVIDER": {"plivo", "exotel"},
    "MESSAGING_PROVIDER": {"dry_run", "twilio", "gupshup", "plivo", "msg91", "meta_cloud", "webhook"},
    "OTP_PROVIDER": {"", "dry_run", "msg91", "meta_cloud", "twilio", "plivo"},
    "CASHFREE_ENV": {"sandbox", "production"},
}

_INT_RANGES: dict[str, tuple[int, int]] = {
    "SMTP_PORT": (1, 65535),
    "MSG91_OTP_EXPIRY_MINUTES": (1, 60),
}


@dataclass(frozen=True)
class IntegrationFieldSpec:
    """Metadata describing one environment setting belonging to an integration."""

    env_key: str
    attr_name: str
    label: str
    is_secret: bool = False
    required: bool = False
    input_type: str = "text"  # text | password | select | number | url
    placeholder: str = ""
    options: tuple[str, ...] = ()
    help_text: str = ""


@dataclass(frozen=True)
class IntegrationProviderSpec:
    """Canonical specification for an external API integration."""

    id: str
    name: str
    category: str
    category_label: str
    description: str
    official_console_url: str
    api_keys_url: str
    docs_url: str
    roles: tuple[str, ...] = ()
    webhook_path: str = ""
    webhook_label: str = ""
    supports_test: bool = True
    fields: tuple[IntegrationFieldSpec, ...] = field(default_factory=tuple)


INTEGRATION_PROVIDERS: tuple[IntegrationProviderSpec, ...] = (
    IntegrationProviderSpec(
        id="livekit",
        name="LiveKit Cloud",
        category="voice_sip",
        category_label="Voice & SIP",
        description="Real-time WebRTC audio transport, voice worker rooms, and inbound SIP trunking.",
        official_console_url="https://cloud.livekit.io",
        api_keys_url="https://cloud.livekit.io/projects/p_/settings/keys",
        docs_url="https://docs.livekit.io/sip/",
        roles=("voice_sip",),
        fields=(
            IntegrationFieldSpec(
                env_key="LIVEKIT_URL",
                attr_name="livekit_url",
                label="WebSocket URL",
                required=True,
                input_type="url",
                placeholder="wss://your-project.livekit.cloud",
            ),
            IntegrationFieldSpec(
                env_key="LIVEKIT_API_KEY",
                attr_name="livekit_api_key",
                label="API Key",
                is_secret=True,
                required=True,
                input_type="password",
                placeholder="API...",
            ),
            IntegrationFieldSpec(
                env_key="LIVEKIT_API_SECRET",
                attr_name="livekit_api_secret",
                label="API Secret",
                is_secret=True,
                required=True,
                input_type="password",
            ),
            IntegrationFieldSpec(
                env_key="LIVEKIT_SIP_TRUNK_URI",
                attr_name="livekit_sip_trunk_uri",
                label="SIP Trunk URI",
                placeholder="sip:trunk-id@sip.livekit.cloud",
            ),
        ),
    ),
    IntegrationProviderSpec(
        id="sarvam",
        name="Sarvam AI",
        category="speech_ai",
        category_label="Speech & AI",
        description="Indic speech-to-text (Saaras), conversational LLM, Bulbul TTS, and consented voice cloning.",
        official_console_url="https://dashboard.sarvam.ai",
        api_keys_url="https://dashboard.sarvam.ai",
        docs_url="https://docs.sarvam.ai",
        roles=("stt", "llm", "tts"),
        fields=(
            IntegrationFieldSpec(
                env_key="SARVAM_API_KEY",
                attr_name="sarvam_api_key",
                label="API Subscription Key",
                is_secret=True,
                required=True,
                input_type="password",
            ),
            IntegrationFieldSpec(
                env_key="SARVAM_LLM_MODEL",
                attr_name="sarvam_llm_model",
                label="Default LLM Model",
                placeholder="sarvam-105b-conversations",
            ),
        ),
    ),
    IntegrationProviderSpec(
        id="deepgram",
        name="Deepgram",
        category="speech_ai",
        category_label="Speech & AI",
        description="Low-latency streaming Speech-to-Text (Nova-2) and Aura TTS fallback.",
        official_console_url="https://console.deepgram.com",
        api_keys_url="https://console.deepgram.com",
        docs_url="https://developers.deepgram.com/docs",
        roles=("stt", "tts"),
        fields=(
            IntegrationFieldSpec(
                env_key="DEEPGRAM_API_KEY",
                attr_name="deepgram_api_key",
                label="API Key",
                is_secret=True,
                required=True,
                input_type="password",
            ),
        ),
    ),
    IntegrationProviderSpec(
        id="groq",
        name="Groq Cloud",
        category="speech_ai",
        category_label="Speech & AI",
        description="Ultra-fast Llama inference for tool calling and Whisper speech transcription.",
        official_console_url="https://console.groq.com",
        api_keys_url="https://console.groq.com/keys",
        docs_url="https://console.groq.com/docs",
        roles=("llm", "stt"),
        fields=(
            IntegrationFieldSpec(
                env_key="GROQ_API_KEY",
                attr_name="groq_api_key",
                label="API Key",
                is_secret=True,
                required=True,
                input_type="password",
                placeholder="gsk_...",
            ),
            IntegrationFieldSpec(
                env_key="GROQ_MODEL",
                attr_name="groq_model",
                label="Default Model",
                placeholder="llama-3.3-70b-versatile",
            ),
        ),
    ),
    IntegrationProviderSpec(
        id="openai",
        name="OpenAI",
        category="speech_ai",
        category_label="Speech & AI",
        description="GPT-4o / GPT-4o-mini conversational reasoning and structured tool calling.",
        official_console_url="https://platform.openai.com",
        api_keys_url="https://platform.openai.com/api-keys",
        docs_url="https://platform.openai.com/docs",
        roles=("llm",),
        fields=(
            IntegrationFieldSpec(
                env_key="OPENAI_API_KEY",
                attr_name="openai_api_key",
                label="API Key",
                is_secret=True,
                required=True,
                input_type="password",
                placeholder="sk-...",
            ),
            IntegrationFieldSpec(
                env_key="OPENAI_MODEL",
                attr_name="openai_model",
                label="Default Model",
                placeholder="gpt-4o-mini",
            ),
        ),
    ),
    IntegrationProviderSpec(
        id="cartesia",
        name="Cartesia Sonic",
        category="speech_ai",
        category_label="Speech & AI",
        description="Real-time low-latency neural Text-to-Speech synthesis.",
        official_console_url="https://play.cartesia.ai",
        api_keys_url="https://play.cartesia.ai/keys",
        docs_url="https://docs.cartesia.ai",
        roles=("tts",),
        fields=(
            IntegrationFieldSpec(
                env_key="CARTESIA_API_KEY",
                attr_name="cartesia_api_key",
                label="API Key",
                is_secret=True,
                required=True,
                input_type="password",
            ),
        ),
    ),
    IntegrationProviderSpec(
        id="elevenlabs",
        name="ElevenLabs",
        category="speech_ai",
        category_label="Speech & AI",
        description="Expressive multilingual Text-to-Speech and custom voice library.",
        official_console_url="https://elevenlabs.io",
        api_keys_url="https://elevenlabs.io/app/settings/api-keys",
        docs_url="https://elevenlabs.io/docs",
        roles=("tts",),
        fields=(
            IntegrationFieldSpec(
                env_key="ELEVEN_API_KEY",
                attr_name="eleven_api_key",
                label="API Key",
                is_secret=True,
                required=True,
                input_type="password",
            ),
        ),
    ),
    IntegrationProviderSpec(
        id="plivo",
        name="Plivo",
        category="telephony",
        category_label="Telephony & DID",
        description="Indian virtual DID numbers, inbound SIP call routing, and transactional SMS fallback.",
        official_console_url="https://console.plivo.com",
        api_keys_url="https://console.plivo.com/dashboard/",
        docs_url="https://www.plivo.com/docs/",
        roles=("telephony", "messaging", "otp"),
        webhook_path="/telephony/plivo/inbound",
        webhook_label="Plivo Answer URL (POST)",
        fields=(
            IntegrationFieldSpec(
                env_key="PLIVO_AUTH_ID",
                attr_name="plivo_auth_id",
                label="Auth ID",
                required=True,
                placeholder="MA...",
            ),
            IntegrationFieldSpec(
                env_key="PLIVO_AUTH_TOKEN",
                attr_name="plivo_auth_token",
                label="Auth Token",
                is_secret=True,
                required=True,
                input_type="password",
            ),
            IntegrationFieldSpec(
                env_key="PLIVO_DID_NUMBER",
                attr_name="plivo_did_number",
                label="Default DID Number",
                placeholder="+914012345678",
            ),
            IntegrationFieldSpec(
                env_key="PLIVO_SMS_FROM",
                attr_name="plivo_sms_from",
                label="SMS Sender ID / Number",
                placeholder="+914012345678",
            ),
        ),
    ),
    IntegrationProviderSpec(
        id="exotel",
        name="Exotel",
        category="telephony",
        category_label="Telephony & DID",
        description="Indian cloud telephony Exophone DID numbers and inbound Passthru webhooks.",
        official_console_url="https://my.exotel.com",
        api_keys_url="https://my.exotel.com/apisettings/site",
        docs_url="https://developer.exotel.com",
        roles=("telephony",),
        webhook_path="/telephony/exotel/inbound",
        webhook_label="Exotel Passthru Webhook",
        fields=(
            IntegrationFieldSpec(
                env_key="EXOTEL_ACCOUNT_SID",
                attr_name="exotel_account_sid",
                label="Account SID",
                required=True,
            ),
            IntegrationFieldSpec(
                env_key="EXOTEL_API_KEY",
                attr_name="exotel_api_key",
                label="API Key",
                is_secret=True,
                required=True,
                input_type="password",
            ),
            IntegrationFieldSpec(
                env_key="EXOTEL_API_TOKEN",
                attr_name="exotel_api_token",
                label="API Token",
                is_secret=True,
                required=True,
                input_type="password",
            ),
            IntegrationFieldSpec(
                env_key="EXOTEL_DID_NUMBER",
                attr_name="exotel_did_number",
                label="Default Exophone DID",
                placeholder="+918012345678",
            ),
        ),
    ),
    IntegrationProviderSpec(
        id="meta_cloud",
        name="Meta WhatsApp Cloud API",
        category="messaging",
        category_label="Messaging & OTP",
        description="Direct Meta Graph API for WhatsApp Business outbound templates, Embedded Signup, and zero-markup OTPs.",
        official_console_url="https://business.facebook.com",
        api_keys_url="https://developers.facebook.com/apps/",
        docs_url="https://developers.facebook.com/docs/whatsapp/cloud-api",
        roles=("messaging", "otp"),
        webhook_path="/webhooks/whatsapp/status",
        webhook_label="Meta WhatsApp Webhook URL",
        fields=(
            IntegrationFieldSpec(
                env_key="META_WHATSAPP_PHONE_NUMBER_ID",
                attr_name="meta_whatsapp_phone_number_id",
                label="Phone Number ID",
                required=True,
            ),
            IntegrationFieldSpec(
                env_key="META_WHATSAPP_WABA_ID",
                attr_name="meta_whatsapp_waba_id",
                label="WhatsApp Business Account (WABA) ID",
            ),
            IntegrationFieldSpec(
                env_key="META_WHATSAPP_ACCESS_TOKEN",
                attr_name="meta_whatsapp_access_token",
                label="System User Access Token",
                is_secret=True,
                required=True,
                input_type="password",
            ),
            IntegrationFieldSpec(
                env_key="META_WHATSAPP_APP_ID",
                attr_name="meta_whatsapp_app_id",
                label="Meta App ID (for Embedded Signup)",
            ),
            IntegrationFieldSpec(
                env_key="META_WHATSAPP_APP_SECRET",
                attr_name="meta_whatsapp_app_secret",
                label="Meta App Secret (Webhook HMAC)",
                is_secret=True,
                input_type="password",
            ),
            IntegrationFieldSpec(
                env_key="META_WHATSAPP_VERIFY_TOKEN",
                attr_name="meta_whatsapp_verify_token",
                label="Webhook Verify Token",
            ),
            IntegrationFieldSpec(
                env_key="META_WHATSAPP_VISIT_TEMPLATE",
                attr_name="meta_whatsapp_visit_template",
                label="Visit Confirmation Template",
                placeholder="irecep_visit_confirmed",
            ),
            IntegrationFieldSpec(
                env_key="META_WHATSAPP_OTP_TEMPLATE",
                attr_name="meta_whatsapp_otp_template",
                label="Auth OTP Template",
                placeholder="irecep_otp_auth",
            ),
            IntegrationFieldSpec(
                env_key="OTP_CHANNEL_ORDER",
                attr_name="otp_channel_order",
                label="OTP Channel Order",
                placeholder="whatsapp,sms",
            ),
        ),
    ),
    IntegrationProviderSpec(
        id="msg91",
        name="MSG91",
        category="messaging",
        category_label="Messaging & OTP",
        description="India-first WhatsApp Business, DLT transactional SMS, and mobile OTP verification.",
        official_console_url="https://control.msg91.com",
        api_keys_url="https://control.msg91.com/user/index.php#api",
        docs_url="https://docs.msg91.com",
        roles=("messaging", "otp"),
        fields=(
            IntegrationFieldSpec(
                env_key="MSG91_AUTH_KEY",
                attr_name="msg91_auth_key",
                label="Auth Key",
                is_secret=True,
                required=True,
                input_type="password",
            ),
            IntegrationFieldSpec(
                env_key="MSG91_OTP_TEMPLATE_ID",
                attr_name="msg91_otp_template_id",
                label="OTP Template ID",
            ),
            IntegrationFieldSpec(
                env_key="MSG91_OTP_EXPIRY_MINUTES",
                attr_name="msg91_otp_expiry_minutes",
                label="OTP Expiry (mins)",
                input_type="number",
                placeholder="10",
            ),
            IntegrationFieldSpec(
                env_key="MSG91_SMS_TEMPLATE_ID",
                attr_name="msg91_sms_template_id",
                label="Visit SMS Template ID",
            ),
            IntegrationFieldSpec(
                env_key="MSG91_SMS_AGENT_TEMPLATE_ID",
                attr_name="msg91_sms_agent_template_id",
                label="Agent SMS Template ID",
            ),
            IntegrationFieldSpec(
                env_key="MSG91_SMS_ALERT_TEMPLATE_ID",
                attr_name="msg91_sms_alert_template_id",
                label="Alert SMS Template ID",
            ),
            IntegrationFieldSpec(
                env_key="MSG91_WHATSAPP_INTEGRATED_NUMBER",
                attr_name="msg91_whatsapp_integrated_number",
                label="WhatsApp Integrated Number",
                placeholder="91...",
            ),
            IntegrationFieldSpec(
                env_key="MSG91_WHATSAPP_VISIT_TEMPLATE",
                attr_name="msg91_whatsapp_visit_template",
                label="WhatsApp Visit Template",
            ),
            IntegrationFieldSpec(
                env_key="MSG91_WHATSAPP_AGENT_TEMPLATE",
                attr_name="msg91_whatsapp_agent_template",
                label="WhatsApp Agent Template",
            ),
            IntegrationFieldSpec(
                env_key="MSG91_WHATSAPP_ALERT_TEMPLATE",
                attr_name="msg91_whatsapp_alert_template",
                label="WhatsApp Alert Template",
            ),
            IntegrationFieldSpec(
                env_key="MSG91_WHATSAPP_OTP_TEMPLATE",
                attr_name="msg91_whatsapp_otp_template",
                label="WhatsApp OTP Template",
            ),
            IntegrationFieldSpec(
                env_key="MSG91_WHATSAPP_LANGUAGE_CODE",
                attr_name="msg91_whatsapp_language_code",
                label="WhatsApp Language Code",
                placeholder="en",
            ),
        ),
    ),
    IntegrationProviderSpec(
        id="twilio",
        name="Twilio",
        category="messaging",
        category_label="Messaging & OTP",
        description="Global WhatsApp Business API and programmable SMS notifications.",
        official_console_url="https://console.twilio.com",
        api_keys_url="https://console.twilio.com",
        docs_url="https://www.twilio.com/docs/messaging",
        roles=("messaging", "otp"),
        fields=(
            IntegrationFieldSpec(
                env_key="TWILIO_ACCOUNT_SID",
                attr_name="twilio_account_sid",
                label="Account SID",
                required=True,
                placeholder="AC...",
            ),
            IntegrationFieldSpec(
                env_key="TWILIO_AUTH_TOKEN",
                attr_name="twilio_auth_token",
                label="Auth Token",
                is_secret=True,
                required=True,
                input_type="password",
            ),
            IntegrationFieldSpec(
                env_key="TWILIO_WHATSAPP_FROM",
                attr_name="twilio_whatsapp_from",
                label="WhatsApp From",
                placeholder="whatsapp:+14155238886",
            ),
            IntegrationFieldSpec(
                env_key="TWILIO_SMS_FROM",
                attr_name="twilio_sms_from",
                label="SMS From Number",
                placeholder="+1...",
            ),
        ),
    ),
    IntegrationProviderSpec(
        id="gupshup",
        name="Gupshup",
        category="messaging",
        category_label="Messaging & OTP",
        description="WhatsApp Business messaging gateway for appointment confirmations.",
        official_console_url="https://www.gupshup.io",
        api_keys_url="https://www.gupshup.io/developer/home",
        docs_url="https://docs.gupshup.io",
        roles=("messaging",),
        fields=(
            IntegrationFieldSpec(
                env_key="GUPSHUP_API_KEY",
                attr_name="gupshup_api_key",
                label="API Key",
                is_secret=True,
                required=True,
                input_type="password",
            ),
            IntegrationFieldSpec(
                env_key="GUPSHUP_APP_NAME",
                attr_name="gupshup_app_name",
                label="App Name",
                required=True,
            ),
            IntegrationFieldSpec(
                env_key="GUPSHUP_SOURCE_NUMBER",
                attr_name="gupshup_source_number",
                label="Source WhatsApp Number",
            ),
        ),
    ),
    IntegrationProviderSpec(
        id="google_calendar",
        name="Google Calendar & OAuth",
        category="calendar",
        category_label="Calendar & OAuth",
        description="Two-way Google Calendar slot checks, event creation, and per-tenant OAuth 2.0 sign-in.",
        official_console_url="https://console.cloud.google.com/apis/credentials",
        api_keys_url="https://console.cloud.google.com/apis/credentials",
        docs_url="https://developers.google.com/calendar/api/guides/overview",
        roles=("calendar",),
        webhook_path="/api/v1/clients/{client_id}/google-oauth/callback",
        webhook_label="OAuth Redirect Callback Pattern",
        fields=(
            IntegrationFieldSpec(
                env_key="GOOGLE_OAUTH_CLIENT_ID",
                attr_name="google_oauth_client_id",
                label="OAuth Client ID",
                required=True,
                placeholder="...apps.googleusercontent.com",
            ),
            IntegrationFieldSpec(
                env_key="GOOGLE_OAUTH_CLIENT_SECRET",
                attr_name="google_oauth_client_secret",
                label="OAuth Client Secret",
                is_secret=True,
                required=True,
                input_type="password",
            ),
            IntegrationFieldSpec(
                env_key="GOOGLE_OAUTH_REDIRECT_URI",
                attr_name="google_oauth_redirect_uri",
                label="OAuth Redirect URI",
                input_type="url",
                placeholder="https://yourdomain.com/api/v1/clients/oauth/google/callback",
            ),
            IntegrationFieldSpec(
                env_key="GOOGLE_OAUTH_STATE_SECRET",
                attr_name="google_oauth_state_secret",
                label="OAuth State Signing Secret",
                is_secret=True,
                input_type="password",
            ),
            IntegrationFieldSpec(
                env_key="GOOGLE_CALENDAR_CREDENTIALS_FILE",
                attr_name="google_calendar_credentials_file",
                label="Service Account JSON Path (Fallback)",
                placeholder="secrets/google-calendar-sa.json",
            ),
            IntegrationFieldSpec(
                env_key="GOOGLE_CALENDAR_DEFAULT_ID",
                attr_name="google_calendar_default_id",
                label="Default Calendar ID",
                placeholder="primary",
            ),
        ),
    ),
    IntegrationProviderSpec(
        id="supabase",
        name="Supabase / PostgreSQL",
        category="database",
        category_label="Database & Storage",
        description="Primary PostgreSQL persistence with Row-Level Security (RLS) and optional Supabase REST.",
        official_console_url="https://supabase.com/dashboard",
        api_keys_url="https://supabase.com/dashboard/project/_/settings/api",
        docs_url="https://supabase.com/docs",
        roles=("database",),
        fields=(
            IntegrationFieldSpec(
                env_key="DATABASE_URL",
                attr_name="database_url",
                label="PostgreSQL Connection URI",
                is_secret=True,
                required=True,
                input_type="password",
                placeholder="postgresql://user:pass@host:5432/db",
            ),
            IntegrationFieldSpec(
                env_key="SUPABASE_URL",
                attr_name="supabase_url",
                label="Supabase Project URL",
                input_type="url",
                placeholder="https://your-project.supabase.co",
            ),
            IntegrationFieldSpec(
                env_key="SUPABASE_SERVICE_ROLE_KEY",
                attr_name="supabase_service_role_key",
                label="Service Role Key",
                is_secret=True,
                input_type="password",
            ),
        ),
    ),
    IntegrationProviderSpec(
        id="cashfree",
        name="Cashfree Payment Gateway",
        category="payments",
        category_label="Payments & Billing",
        description="Automated SaaS checkout orders, UPI/Cards/Netbanking capture, and GST invoice webhooks.",
        official_console_url="https://merchant.cashfree.com",
        api_keys_url="https://merchant.cashfree.com/merchants/pg/developers/api-keys",
        docs_url="https://www.cashfree.com/docs/api-reference/payments/latest",
        roles=("payments",),
        webhook_path="/api/v1/billing/cashfree/webhook",
        webhook_label="Cashfree Payment Webhook",
        fields=(
            IntegrationFieldSpec(
                env_key="CASHFREE_APP_ID",
                attr_name="cashfree_app_id",
                label="App ID (Client ID)",
                required=True,
            ),
            IntegrationFieldSpec(
                env_key="CASHFREE_SECRET_KEY",
                attr_name="cashfree_secret_key",
                label="Secret Key",
                is_secret=True,
                required=True,
                input_type="password",
            ),
            IntegrationFieldSpec(
                env_key="CASHFREE_ENV",
                attr_name="cashfree_env",
                label="Environment",
                input_type="select",
                options=("sandbox", "production"),
            ),
            IntegrationFieldSpec(
                env_key="CASHFREE_API_VERSION",
                attr_name="cashfree_api_version",
                label="API Version",
                placeholder="2026-01-01",
            ),
        ),
    ),
    IntegrationProviderSpec(
        id="direct_upi",
        name="Direct UPI & GST Billing",
        category="payments",
        category_label="Payments & Billing",
        description="Zero-fee merchant VPA QR collection with UTR reconciliation and GST supplier identity.",
        official_console_url="https://www.npci.org.in/what-we-do/upi/product-overview",
        api_keys_url="https://www.npci.org.in/what-we-do/upi/product-overview",
        docs_url="https://www.gst.gov.in",
        roles=("payments",),
        supports_test=False,
        fields=(
            IntegrationFieldSpec(
                env_key="MERCHANT_UPI_ID",
                attr_name="merchant_upi_id",
                label="Merchant UPI ID (VPA)",
                required=True,
                placeholder="darion@upi",
            ),
            IntegrationFieldSpec(
                env_key="MERCHANT_UPI_NAME",
                attr_name="merchant_upi_name",
                label="Payee Display Name",
                placeholder="Darion Group Technologies",
            ),
            IntegrationFieldSpec(
                env_key="MERCHANT_ALERT_PHONE",
                attr_name="merchant_alert_phone",
                label="Merchant Alert Phone",
                placeholder="+91...",
            ),
            IntegrationFieldSpec(
                env_key="SUPPLIER_LEGAL_NAME",
                attr_name="supplier_legal_name",
                label="Supplier Legal Name",
            ),
            IntegrationFieldSpec(
                env_key="SUPPLIER_GSTIN",
                attr_name="supplier_gstin",
                label="Supplier GSTIN",
            ),
            IntegrationFieldSpec(
                env_key="SUPPLIER_STATE_CODE",
                attr_name="supplier_state_code",
                label="Supplier State Code",
                placeholder="36",
            ),
        ),
    ),
    IntegrationProviderSpec(
        id="smtp",
        name="SMTP Transactional Email",
        category="email",
        category_label="Email & Alerts",
        description="SMTP relay for password resets, team invitations, and GST invoice delivery.",
        official_console_url="https://resend.com/domains",
        api_keys_url="https://resend.com/api-keys",
        docs_url="https://datatracker.ietf.org/doc/html/rfc5321",
        roles=("email",),
        fields=(
            IntegrationFieldSpec(
                env_key="SMTP_HOST",
                attr_name="smtp_host",
                label="SMTP Host",
                required=True,
                placeholder="smtp.resend.com",
            ),
            IntegrationFieldSpec(
                env_key="SMTP_PORT",
                attr_name="smtp_port",
                label="SMTP Port",
                input_type="number",
                placeholder="587",
            ),
            IntegrationFieldSpec(
                env_key="SMTP_USER",
                attr_name="smtp_user",
                label="SMTP Username",
            ),
            IntegrationFieldSpec(
                env_key="SMTP_PASSWORD",
                attr_name="smtp_password",
                label="SMTP Password",
                is_secret=True,
                input_type="password",
            ),
            IntegrationFieldSpec(
                env_key="SMTP_FROM",
                attr_name="smtp_from",
                label="From Email Address",
                placeholder="noreply@ireceptionist.in",
            ),
        ),
    ),
)

PROVIDER_BY_ID: dict[str, IntegrationProviderSpec] = {p.id: p for p in INTEGRATION_PROVIDERS}


def mask_secret(value: str) -> str:
    """Return a masked representation without exposing secret material."""
    raw = (value or "").strip()
    if not raw:
        return ""
    if len(raw) <= 6:
        return "••••"
    return f"••••{raw[-4:]}"


def _provider_status(spec: IntegrationProviderSpec, settings: AppSettings) -> str:
    if spec.id == "cashfree":
        if is_cashfree_configured(settings):
            return "connected"
        if settings.cashfree_app_id.strip() or settings.cashfree_secret_key.strip():
            return "partial"
        return "not_configured"
    if spec.id == "direct_upi":
        return "connected" if is_direct_upi_configured(settings) else "not_configured"

    req_fields = [f for f in spec.fields if f.required]
    any_set = any(bool(str(getattr(settings, f.attr_name, "")).strip()) for f in spec.fields)
    if not req_fields:
        return "connected" if any_set else "not_configured"
    req_set = sum(1 for f in req_fields if bool(str(getattr(settings, f.attr_name, "")).strip()))
    if req_set == len(req_fields):
        return "connected"
    if req_set > 0 or any_set:
        return "partial"
    return "not_configured"


def _active_roles_for_provider(spec: IntegrationProviderSpec, settings: AppSettings) -> list[str]:
    active: list[str] = []
    if settings.stt_provider.strip().lower() == spec.id:
        active.append("stt")
    if settings.llm_provider.strip().lower() == spec.id:
        active.append("llm")
    if settings.tts_provider.strip().lower() == spec.id:
        active.append("tts")
    if settings.telephony_provider.strip().lower() == spec.id:
        active.append("telephony")
    if settings.messaging_provider.strip().lower() == spec.id:
        active.append("messaging")
    otp_eff = (settings.otp_provider or settings.messaging_provider).strip().lower()
    if otp_eff == spec.id:
        active.append("otp")
    if spec.id in {"livekit", "google_calendar", "supabase"} and _provider_status(spec, settings) == "connected":
        active.extend(spec.roles)
    return sorted(set(active))


def _resolve_webhook_url(spec: IntegrationProviderSpec, settings: AppSettings, base_url: str) -> str:
    if not spec.webhook_path:
        return ""
    base = (settings.public_base_url or base_url or "").strip().rstrip("/")
    if not base:
        return spec.webhook_path
    return f"{base}{spec.webhook_path}"


def build_admin_integrations_snapshot(
    settings: AppSettings,
    clients: list[ClientConfig],
    *,
    request_base_url: str = "",
) -> dict[str, Any]:
    """Build the secret-safe Superadmin Integrations Hub snapshot."""
    usage_by_provider: dict[str, set[str]] = {}
    for cfg in clients:
        for pid in (
            cfg.voice_pipeline.stt_provider,
            cfg.voice_pipeline.llm_provider,
            cfg.voice_pipeline.tts_provider,
        ):
            usage_by_provider.setdefault(pid.lower(), set()).add(cfg.client_id)
        if cfg.integrations.telephony_did.strip():
            usage_by_provider.setdefault(settings.telephony_provider.lower(), set()).add(cfg.client_id)

    providers_out: list[dict[str, Any]] = []
    connected_count = 0
    partial_count = 0
    for spec in INTEGRATION_PROVIDERS:
        status = _provider_status(spec, settings)
        if status == "connected":
            connected_count += 1
        elif status == "partial":
            partial_count += 1
        fields_out = []
        for f in spec.fields:
            raw_val = str(getattr(settings, f.attr_name, "") or "")
            configured = bool(raw_val.strip())
            fields_out.append(
                {
                    "env_key": f.env_key,
                    "label": f.label,
                    "is_secret": f.is_secret,
                    "required": f.required,
                    "input_type": f.input_type,
                    "placeholder": f.placeholder,
                    "options": list(f.options),
                    "help_text": f.help_text,
                    "configured": configured,
                    "value": "" if f.is_secret else raw_val,
                    "masked_value": mask_secret(raw_val) if f.is_secret else "",
                }
            )
        providers_out.append(
            {
                "id": spec.id,
                "name": spec.name,
                "category": spec.category,
                "category_label": spec.category_label,
                "description": spec.description,
                "official_console_url": spec.official_console_url,
                "api_keys_url": spec.api_keys_url,
                "docs_url": spec.docs_url,
                "roles": list(spec.roles),
                "active_roles": _active_roles_for_provider(spec, settings),
                "status": status,
                "supports_test": spec.supports_test,
                "webhook_url": _resolve_webhook_url(spec, settings, request_base_url),
                "webhook_label": spec.webhook_label,
                "tenant_ids": sorted(usage_by_provider.get(spec.id, set())),
                "fields": fields_out,
            }
        )

    categories = [
        {"id": "all", "label": "All Integrations"},
        {"id": "voice_sip", "label": "Voice & SIP"},
        {"id": "speech_ai", "label": "Speech & AI"},
        {"id": "telephony", "label": "Telephony & DID"},
        {"id": "messaging", "label": "Messaging & OTP"},
        {"id": "calendar", "label": "Calendar & OAuth"},
        {"id": "database", "label": "Database & Storage"},
        {"id": "payments", "label": "Payments & Billing"},
        {"id": "email", "label": "Email & Alerts"},
    ]

    return {
        "environment": settings.app_env,
        "env_writable": settings.app_env.lower() != "test",
        "active_defaults": {
            "stt_provider": settings.stt_provider,
            "llm_provider": settings.llm_provider,
            "tts_provider": settings.tts_provider,
            "telephony_provider": settings.telephony_provider,
            "messaging_provider": settings.messaging_provider,
            "otp_provider": settings.otp_provider,
        },
        "summary": {
            "total": len(providers_out),
            "connected": connected_count,
            "partial": partial_count,
            "not_configured": len(providers_out) - connected_count - partial_count,
        },
        "categories": categories,
        "providers": providers_out,
    }


def _validate_env_value(env_key: str, raw_value: str) -> str:
    if any(ch in raw_value for ch in ("\r", "\n", "\x00")):
        raise ValueError(f"Invalid control characters in {env_key}.")
    val = raw_value.strip()
    if env_key in _ALLOWED_ENUMS and val not in _ALLOWED_ENUMS[env_key]:
        allowed = ", ".join(sorted(_ALLOWED_ENUMS[env_key]))
        raise ValueError(f"{env_key} must be one of: {allowed}.")
    if env_key in _INT_RANGES and val:
        lo, hi = _INT_RANGES[env_key]
        try:
            num = int(val)
        except ValueError as exc:
            raise ValueError(f"{env_key} must be an integer.") from exc
        if not (lo <= num <= hi):
            raise ValueError(f"{env_key} must be between {lo} and {hi}.")
    if val and env_key in {"SUPABASE_URL", "GOOGLE_OAUTH_REDIRECT_URI"}:
        parsed = urlparse(val)
        if parsed.scheme.lower() not in {"https", "http"} or not parsed.netloc:
            raise ValueError(f"{env_key} must be a valid http(s) URL.")
    if val and env_key == "LIVEKIT_URL":
        parsed = urlparse(val)
        if parsed.scheme.lower() not in {"wss", "ws"} or not parsed.netloc:
            raise ValueError("LIVEKIT_URL must be a valid wss:// or ws:// WebSocket URL.")
    return val


def persist_env_updates(
    updates: dict[str, str],
    *,
    settings: AppSettings,
    env_path: Path | None = None,
) -> list[str]:
    """Validate and apply env updates in-process and to `.env` outside test mode."""
    cleaned: dict[str, str] = {}
    for k, v in updates.items():
        cleaned[k] = _validate_env_value(k, v)

    for k, v in cleaned.items():
        os.environ[k] = v

    target_env = env_path if env_path is not None else (
        Path(".env") if settings.app_env.lower() != "test" else None
    )
    if target_env is not None:
        lines = target_env.read_text(encoding="utf-8").splitlines() if target_env.is_file() else []
        remaining = dict(cleaned)
        out: list[str] = []
        for line in lines:
            matched_key = None
            for k in list(remaining):
                if line.startswith(f"{k}="):
                    matched_key = k
                    break
            if matched_key is not None:
                out.append(f"{matched_key}={remaining.pop(matched_key)}")
            else:
                out.append(line)
        for k, v in remaining.items():
            out.append(f"{k}={v}")
        target_env.write_text("\n".join(out) + "\n", encoding="utf-8")

    get_settings.cache_clear()
    return sorted(cleaned.keys())


async def test_provider_connection(provider_id: str, settings: AppSettings) -> dict[str, Any]:
    """Run a non-destructive connectivity / credential probe for an integration."""
    spec = PROVIDER_BY_ID.get(provider_id)
    if spec is None:
        raise KeyError(f"Unknown integration provider: {provider_id}")

    t0 = time.monotonic()
    try:
        ok, detail, status_code = await _probe_provider(provider_id, settings)
    except Exception as exc:  # noqa: BLE001 - return diagnostic result rather than 500
        ok, detail, status_code = False, f"{type(exc).__name__}: {exc}", None
    latency_ms = round((time.monotonic() - t0) * 1000, 1)
    return {
        "provider_id": provider_id,
        "ok": ok,
        "status_code": status_code,
        "latency_ms": latency_ms,
        "detail": detail,
    }


async def _probe_provider(provider_id: str, settings: AppSettings) -> tuple[bool, str, int | None]:
    if provider_id == "supabase":
        if not settings.database_url.strip():
            return False, "DATABASE_URL is not configured.", None
        healthy = await asyncio.to_thread(check_pg_health, settings.database_url)
        return (
            healthy,
            "PostgreSQL connection healthy." if healthy else "PostgreSQL connection check failed.",
            200 if healthy else None,
        )

    if provider_id == "google_calendar":
        has_oauth = bool(
            settings.google_oauth_client_id.strip() and settings.google_oauth_client_secret.strip()
        )
        has_sa = bool(
            settings.google_calendar_credentials_file.strip()
            and Path(settings.google_calendar_credentials_file.strip()).is_file()
        )
        if has_oauth or has_sa:
            mode = "OAuth 2.0 Web App" if has_oauth else "Service Account JSON"
            return True, f"Google Calendar credentials present ({mode}).", 200
        return False, "Configure Google OAuth Client ID/Secret or a Service Account JSON file.", None

    if provider_id == "livekit":
        if not (
            settings.livekit_url.strip()
            and settings.livekit_api_key.strip()
            and settings.livekit_api_secret.strip()
        ):
            return False, "LIVEKIT_URL, LIVEKIT_API_KEY, and LIVEKIT_API_SECRET are required.", None
        parsed = urlparse(settings.livekit_url.strip())
        if parsed.scheme not in {"wss", "ws"} or not parsed.netloc:
            return False, "LIVEKIT_URL must use wss:// or ws://.", None
        http_scheme = "https" if parsed.scheme == "wss" else "http"
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(f"{http_scheme}://{parsed.netloc}/")
        return resp.status_code < 500, f"LiveKit endpoint reachable (HTTP {resp.status_code}).", resp.status_code

    if provider_id == "smtp":
        if not settings.smtp_host.strip():
            return False, "SMTP_HOST is not configured.", None

        def _check_smtp() -> str:
            with smtplib.SMTP(settings.smtp_host.strip(), settings.smtp_port, timeout=5) as server:
                server.ehlo()
                return f"SMTP server {settings.smtp_host}:{settings.smtp_port} responded to EHLO."

        msg = await asyncio.to_thread(_check_smtp)
        return True, msg, 250

    async with httpx.AsyncClient(timeout=5.0) as client:
        if provider_id == "deepgram":
            key = settings.deepgram_api_key.strip()
            if not key:
                return False, "DEEPGRAM_API_KEY is not configured.", None
            resp = await client.get(
                "https://api.deepgram.com/v1/projects",
                headers={"Authorization": f"Token {key}"},
            )
            return resp.status_code == 200, f"Deepgram API returned HTTP {resp.status_code}.", resp.status_code

        if provider_id == "groq":
            key = settings.groq_api_key.strip()
            if not key:
                return False, "GROQ_API_KEY is not configured.", None
            resp = await client.get(
                "https://api.groq.com/openai/v1/models",
                headers={"Authorization": f"Bearer {key}"},
            )
            return resp.status_code == 200, f"Groq API returned HTTP {resp.status_code}.", resp.status_code

        if provider_id == "openai":
            key = settings.openai_api_key.strip()
            if not key:
                return False, "OPENAI_API_KEY is not configured.", None
            resp = await client.get(
                "https://api.openai.com/v1/models",
                headers={"Authorization": f"Bearer {key}"},
            )
            return resp.status_code == 200, f"OpenAI API returned HTTP {resp.status_code}.", resp.status_code

        if provider_id == "sarvam":
            key = settings.sarvam_api_key.strip()
            if not key:
                return False, "SARVAM_API_KEY is not configured.", None
            resp = await client.post(
                "https://api.sarvam.ai/text-to-speech",
                headers={"api-subscription-key": key},
                json={"text": "test", "target_language_code": "en-IN"},
            )
            ok = resp.status_code in {200, 400, 422}
            detail = (
                "Sarvam API key accepted."
                if ok
                else f"Sarvam API returned HTTP {resp.status_code}."
            )
            return ok, detail, resp.status_code

        if provider_id == "cartesia":
            key = settings.cartesia_api_key.strip()
            if not key:
                return False, "CARTESIA_API_KEY is not configured.", None
            resp = await client.get(
                "https://api.cartesia.ai/voices",
                headers={"X-API-Key": key, "Cartesia-Version": "2024-06-10"},
            )
            return resp.status_code == 200, f"Cartesia API returned HTTP {resp.status_code}.", resp.status_code

        if provider_id == "elevenlabs":
            key = settings.eleven_api_key.strip()
            if not key:
                return False, "ELEVEN_API_KEY is not configured.", None
            resp = await client.get(
                "https://api.elevenlabs.io/v1/user",
                headers={"xi-api-key": key},
            )
            return resp.status_code == 200, f"ElevenLabs API returned HTTP {resp.status_code}.", resp.status_code

        if provider_id == "plivo":
            aid, tok = settings.plivo_auth_id.strip(), settings.plivo_auth_token.strip()
            if not (aid and tok):
                return False, "PLIVO_AUTH_ID and PLIVO_AUTH_TOKEN are required.", None
            auth = base64.b64encode(f"{aid}:{tok}".encode()).decode("ascii")
            resp = await client.get(
                f"https://api.plivo.com/v1/Account/{quote(aid, safe='')}/",
                headers={"Authorization": f"Basic {auth}"},
            )
            return resp.status_code == 200, f"Plivo API returned HTTP {resp.status_code}.", resp.status_code

        if provider_id == "exotel":
            sid = settings.exotel_account_sid.strip()
            key, tok = settings.exotel_api_key.strip(), settings.exotel_api_token.strip()
            if not (sid and key and tok):
                return False, "EXOTEL_ACCOUNT_SID, EXOTEL_API_KEY, and EXOTEL_API_TOKEN are required.", None
            auth = base64.b64encode(f"{key}:{tok}".encode()).decode("ascii")
            resp = await client.get(
                f"https://api.exotel.com/v1/Accounts/{quote(sid, safe='')}",
                headers={"Authorization": f"Basic {auth}"},
            )
            return resp.status_code == 200, f"Exotel API returned HTTP {resp.status_code}.", resp.status_code

        if provider_id == "meta_cloud":
            pn_id = settings.meta_whatsapp_phone_number_id.strip()
            tok = settings.meta_whatsapp_access_token.strip()
            if not (pn_id and tok):
                return False, "META_WHATSAPP_PHONE_NUMBER_ID and META_WHATSAPP_ACCESS_TOKEN are required.", None
            resp = await client.get(
                f"https://graph.facebook.com/v21.0/{quote(pn_id, safe='')}",
                params={"fields": "display_phone_number,verified_name,quality_rating"},
                headers={"Authorization": f"Bearer {tok}"},
            )
            return resp.status_code == 200, f"Meta Graph API returned HTTP {resp.status_code}.", resp.status_code

        if provider_id == "msg91":
            key = settings.msg91_auth_key.strip()
            if not key:
                return False, "MSG91_AUTH_KEY is not configured.", None
            resp = await client.get(
                "https://control.msg91.com/api/v5/user/getBalance",
                headers={"authkey": key},
            )
            return resp.status_code < 400, f"MSG91 API returned HTTP {resp.status_code}.", resp.status_code

        if provider_id == "twilio":
            sid, tok = settings.twilio_account_sid.strip(), settings.twilio_auth_token.strip()
            if not (sid and tok):
                return False, "TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN are required.", None
            auth = base64.b64encode(f"{sid}:{tok}".encode()).decode("ascii")
            resp = await client.get(
                f"https://api.twilio.com/2010-04-01/Accounts/{quote(sid, safe='')}.json",
                headers={"Authorization": f"Basic {auth}"},
            )
            return resp.status_code == 200, f"Twilio API returned HTTP {resp.status_code}.", resp.status_code

        if provider_id == "gupshup":
            key = settings.gupshup_api_key.strip()
            app_name = settings.gupshup_app_name.strip()
            if not (key and app_name):
                return False, "GUPSHUP_API_KEY and GUPSHUP_APP_NAME are required.", None
            resp = await client.get(
                f"https://api.gupshup.io/sm/api/v1/users/{quote(app_name, safe='')}",
                headers={"apikey": key},
            )
            return resp.status_code < 400, f"Gupshup API returned HTTP {resp.status_code}.", resp.status_code

        if provider_id == "cashfree":
            if not is_cashfree_configured(settings):
                return False, "CASHFREE_APP_ID and CASHFREE_SECRET_KEY are required.", None
            base = (
                "https://api.cashfree.com/pg"
                if settings.cashfree_env.strip().lower() == "production"
                else "https://sandbox.cashfree.com/pg"
            )
            resp = await client.get(
                f"{base}/orders/probe_nonexistent_order",
                headers={
                    "x-client-id": settings.cashfree_app_id.strip(),
                    "x-client-secret": settings.cashfree_secret_key.strip(),
                    "x-api-version": settings.cashfree_api_version.strip() or "2026-01-01",
                },
            )
            ok = resp.status_code in {200, 404}
            detail = (
                f"Cashfree {settings.cashfree_env} credentials accepted (HTTP {resp.status_code})."
                if ok
                else f"Cashfree API returned HTTP {resp.status_code}."
            )
            return ok, detail, resp.status_code

    return False, f"No live probe defined for {provider_id}.", None
