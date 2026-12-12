"""Pydantic schemas for modular per-client configuration profiles."""

from typing import Literal

from pydantic import BaseModel, Field


class OperatingHours(BaseModel):
    weekdays: str = "09:00-20:00"
    weekends: str = "09:30-19:00"


class AgencyProfile(BaseModel):
    name: str
    city: str
    timezone: str = "Asia/Kolkata"
    operating_hours: OperatingHours = Field(default_factory=OperatingHours)
    failover_agent_name: str
    failover_agent_phone: str
    agent_email: str = ""
    agent_name: str = "Kavya"


class VoicePipelineProfile(BaseModel):
    stt_provider: Literal["deepgram", "groq", "sarvam"] = "deepgram"
    stt_model: str = "nova-2"
    stt_language: str = "en-IN"
    llm_provider: Literal["sarvam", "groq", "openai"] = "groq"
    llm_model: str = "llama-3.3-70b-versatile"
    tts_provider: Literal["sarvam", "cartesia", "elevenlabs", "deepgram"] = "sarvam"
    tts_model: str = "bulbul:v3"
    tts_voice: str = "priya"
    tts_language: str = "en-IN"
    min_interruption_duration: float = Field(default=0.55, ge=0.1, le=2.0)
    allow_interruptions: bool = True


class QualificationRules(BaseModel):
    priorities: list[str] = Field(default_factory=list, max_length=12)
    extra_questions: list[str] = Field(default_factory=list, max_length=12)
    min_budget_inr: int = Field(default=0, ge=0)
    currency_display: str = "INR (Lakhs / Crores)"
    target_localities: list[str] = Field(default_factory=list)
    supported_asset_categories: list[str] = Field(default_factory=list)
    supported_timelines: list[str] = Field(default_factory=list)


class PropertyListing(BaseModel):
    project_id: str
    name: str
    asset_category: str
    locality: str
    area_range_sqft: str
    price_band_inr: str
    highlights: list[str] = Field(default_factory=list)
    brochure_url: str = ""
    brochure_filename: str = ""


class FAQItem(BaseModel):
    question: str
    answer: str


class ClientIntegrations(BaseModel):
    google_calendar_id: str = "primary"
    google_credentials_file: str = ""
    telephony_did: str = ""
    visit_duration_minutes: int = Field(default=45, ge=15, le=180)
    slot_window_start_hour: int = Field(default=10, ge=0, le=23)
    slot_window_end_hour: int = Field(default=18, ge=1, le=23)
    notification_webhook_url: str = ""
    whatsapp_enabled: bool = True
    sms_enabled: bool = True
    live_transfer_enabled: bool = True
    transfer_target_phone: str = ""
    transfer_only_during_hours: bool = True


class ClientConfig(BaseModel):
    """Versioned single-tenant configuration profile for an agency/vertical."""

    version: str = "1.0"
    client_id: str
    vertical: Literal["real_estate", "clinic", "service_firm"] = "real_estate"
    agency: AgencyProfile
    voice_pipeline: VoicePipelineProfile = Field(default_factory=VoicePipelineProfile)
    qualification: QualificationRules = Field(default_factory=QualificationRules)
    inventory: list[PropertyListing] = Field(default_factory=list)
    faqs: list[FAQItem] = Field(default_factory=list)
    integrations: ClientIntegrations = Field(default_factory=ClientIntegrations)
    custom_instructions: str = ""
    autonomous_workflows: list[str] = Field(
        default_factory=lambda: [
            "missed_call_callback",
            "nurture_followup",
            "reschedule_recovery",
            "human_escalation",
        ]
    )
