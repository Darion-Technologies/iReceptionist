"""Autonomous Prompt-to-Agent planner, builder, self-verifier, and launcher."""

from __future__ import annotations

import json
import logging
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

import httpx
from pydantic import BaseModel, Field

from ireceptionist.config import (
    ClientConfig,
    ClientConfigNotFoundError,
    build_agent_instructions,
    list_client_configs,
    load_client_config,
    save_client_config,
    validate_unique_did,
)
from ireceptionist.config.schema import (
    AgencyProfile,
    ClientIntegrations,
    FAQItem,
    OperatingHours,
    PropertyListing,
    QualificationRules,
    VoicePipelineProfile,
)
from ireceptionist.evals import EvaluationStorage
from ireceptionist.evals.runner import (
    compute_agent_version,
    run_tenant_digital_twin_eval,
)
from ireceptionist.integrations.auth_storage import AuthStorage
from ireceptionist.knowledge import KnowledgeStorage
from ireceptionist.knowledge.storage import (
    KnowledgeSourceType,
    detect_prompt_injection_signals,
    sanitize_untrusted_text,
)
from ireceptionist.operations.policies import (
    WORKFLOW_REGISTRY,
    PolicyViolationError,
    StructuredActionProposal,
    evaluate_action_policy,
)
from ireceptionist.settings import AppSettings

logger = logging.getLogger(__name__)

_CITY_ALIASES: dict[str, str] = {
    "hyderabad": "Hyderabad",
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "mumbai": "Mumbai",
    "delhi": "New Delhi",
    "new delhi": "New Delhi",
    "chennai": "Chennai",
    "pune": "Pune",
    "kolkata": "Kolkata",
    "ahmedabad": "Ahmedabad",
    "jaipur": "Jaipur",
    "kochi": "Kochi",
    "gurgaon": "Gurugram",
    "gurugram": "Gurugram",
    "noida": "Noida",
    "visakhapatnam": "Visakhapatnam",
    "vizag": "Visakhapatnam",
    "vijayawada": "Vijayawada",
    "surat": "Surat",
    "chandigarh": "Chandigarh",
    "indore": "Indore",
    "lucknow": "Lucknow",
    "coimbatore": "Coimbatore",
}

_CLINIC_KW = (
    "clinic",
    "dental",
    "dentist",
    "hospital",
    "doctor",
    "dr.",
    "patient",
    "ortho",
    "derma",
    "skin",
    "physio",
    "health",
    "medical",
    "diagnostic",
    "eye care",
    "pediatric",
    "ent",
    "implant",
    "root canal",
)
_REALTY_KW = (
    "realty",
    "estate",
    "estates",
    "property",
    "properties",
    "plot",
    "plots",
    "villa",
    "villas",
    "flat",
    "flats",
    "apartment",
    "apartments",
    "bhk",
    "rera",
    "builder",
    "housing",
    "real estate",
    "site visit",
)
_SERVICE_KW = (
    "firm",
    "agency",
    "studio",
    "salon",
    "spa",
    "legal",
    "law",
    "chartered",
    "tax",
    "accounting",
    "consulting",
    "consultancy",
    "repair",
    "academy",
    "coaching",
    "gym",
    "fitness",
    "wellness",
    "architecture",
    "interior",
    "garage",
    "service",
)


class PlannedKnowledgeDoc(BaseModel):
    title: str = Field(min_length=2, max_length=160)
    source_type: KnowledgeSourceType = "policy"
    content_text: str = Field(min_length=5, max_length=20000)


class AgentBlueprint(BaseModel):
    """Structured architecture plan produced from a natural-language prompt."""

    proposed_client_id: str
    vertical: Literal["real_estate", "clinic", "service_firm"] = "service_firm"
    agency_name: str
    city: str = "Hyderabad"
    timezone: str = "Asia/Kolkata"
    weekdays: str = "09:00-20:00"
    weekends: str = "09:30-19:00"
    agent_persona_name: str = "Kavya"
    failover_agent_name: str = "Desk Coordinator"
    failover_agent_phone: str = "+919000000000"
    agent_email: str = ""
    stt_language: str = "en-IN"
    tts_voice: str = "priya"
    custom_instructions: str = ""
    min_budget_inr: int = Field(default=0, ge=0)
    target_localities: list[str] = Field(default_factory=list)
    supported_asset_categories: list[str] = Field(default_factory=list)
    supported_timelines: list[str] = Field(default_factory=lambda: ["Immediate", "1-3 months"])
    inventory: list[PropertyListing] = Field(default_factory=list)
    faqs: list[FAQItem] = Field(default_factory=list)
    knowledge_docs: list[PlannedKnowledgeDoc] = Field(default_factory=list)
    autonomous_workflows: list[str] = Field(
        default_factory=lambda: [
            "missed_call_callback",
            "nurture_followup",
            "reschedule_recovery",
            "human_escalation",
        ]
    )
    visit_duration_minutes: int = Field(default=45, ge=15, le=180)
    slot_window_start_hour: int = Field(default=10, ge=0, le=22)
    slot_window_end_hour: int = Field(default=18, ge=1, le=23)
    whatsapp_enabled: bool = True
    sms_enabled: bool = True
    planning_notes: list[str] = Field(default_factory=list)
    planner_mode: Literal["llm", "deterministic"] = "deterministic"


class PlanStepResult(BaseModel):
    step_id: str
    title: str
    description: str
    status: Literal["planned", "completed", "repaired", "failed"] = "planned"
    duration_ms: float = 0.0
    output_summary: str = ""
    artifacts: dict[str, Any] = Field(default_factory=dict)


class PromptToAgentRequest(BaseModel):
    prompt: str = Field(min_length=10, max_length=6000)
    client_id: str | None = Field(default=None, max_length=64)
    auto_execute: bool = True
    owner_name: str = Field(default="", max_length=120)
    owner_phone: str = Field(default="", max_length=32)
    owner_email: str = Field(default="", max_length=160)


class PromptToAgentRunRecord(BaseModel):
    run_id: str
    client_id: str
    prompt: str
    status: Literal["planned", "executing", "live", "failed"] = "planned"
    planner_mode: Literal["llm", "deterministic"] = "deterministic"
    blueprint: AgentBlueprint
    steps: list[PlanStepResult] = Field(default_factory=list)
    evaluation: dict[str, Any] | None = None
    agent_version: str = ""
    instructions_preview: str = ""
    created_by_user_id: str | None = None
    created_at: str
    completed_at: str | None = None
    links: dict[str, str] = Field(default_factory=dict)


def _unique_slug(
    agency_name: str,
    configs_dir: Path,
    *,
    database_url: str = "",
) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", agency_name.lower()).strip("_")[:42] or "agent_desk"
    if len(base) < 2:
        base = f"agent_{base}"
    existing_ids = {
        cfg.client_id
        for cfg in list_client_configs(configs_dir, database_url=database_url)
    }
    candidate = base
    suffix = 2
    while candidate in existing_ids or (configs_dir / f"{candidate}.yaml").is_file():
        candidate = f"{base[:38]}_{suffix}"
        suffix += 1
    return candidate


def _detect_vertical(text: str) -> Literal["real_estate", "clinic", "service_firm"]:
    low = text.lower()
    scores = {
        "clinic": sum(1 for kw in _CLINIC_KW if kw in low),
        "real_estate": sum(1 for kw in _REALTY_KW if kw in low),
        "service_firm": sum(1 for kw in _SERVICE_KW if kw in low),
    }
    best = max(scores, key=lambda k: scores[k])
    if scores[best] == 0:
        return "service_firm"
    return best  # type: ignore[return-value]


def _extract_city(text: str, fallback: str = "Hyderabad") -> str:
    low = text.lower()
    for alias, canonical in _CITY_ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", low):
            return canonical
    m = re.search(r"\b(?:in|at)\s+([A-Z][a-z]{2,24}(?:\s+[A-Z][a-z]{2,20})?)\b", text)
    if m:
        candidate = m.group(1).strip()
        if candidate.lower() not in {"india", "english", "telugu", "hindi", "morning", "evening"}:
            return candidate
    return fallback


def _extract_agency_name(text: str, vertical: str, city: str) -> str:
    patterns = [
        r"(?:receptionist|agent|desk|bot|assistant)\s+for\s+([A-Z0-9][A-Za-z0-9&'.\-\s]{2,55}?)(?=\s+(?:in|at|open|with|based|located|offering|serving)\b|[,.;\n]|$)",
        r"(?:business|company|brand|clinic|agency|firm|studio)\s+(?:named|called|is)\s+([A-Z0-9][A-Za-z0-9&'.\-\s]{2,55}?)(?=\s+(?:in|at|open|with)\b|[,.;\n]|$)",
        r"\bfor\s+([A-Z][A-Za-z0-9&'.\-]+(?:\s+[A-Z0-9][A-Za-z0-9&'.\-]+){0,4})\b",
    ]
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            name = re.sub(r"\s+", " ", m.group(1)).strip(" ,.-:")
            if len(name) >= 3 and name.lower() not in {"a", "an", "the", "my", "our"}:
                return name[:80]
    default_suffix = {
        "real_estate": "Signature Realty",
        "clinic": "Care Clinic",
        "service_firm": "Advisory Desk",
    }[vertical]
    return f"{city} {default_suffix}"


def _parse_hour_token(raw_hour: str, raw_min: str | None, ampm: str | None) -> int:
    hour = int(raw_hour)
    if ampm:
        ap = ampm.lower()
        if ap == "pm" and hour < 12:
            hour += 12
        elif ap == "am" and hour == 12:
            hour = 0
    return max(0, min(23, hour))


def _format_hhmm(raw_hour: str, raw_min: str | None, ampm: str | None) -> str:
    h = _parse_hour_token(raw_hour, raw_min, ampm)
    m = int(raw_min) if raw_min else 0
    return f"{h:02d}:{max(0, min(59, m)):02d}"


def _extract_hours_and_slots(text: str) -> tuple[str, str, int, int, int]:
    weekdays = "09:00-20:00"
    weekends = "09:30-19:00"
    start_hour = 10
    end_hour = 18
    duration = 45

    time_range_re = re.compile(
        r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*(?:-|to|–)\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm)?",
        re.IGNORECASE,
    )
    matches = list(time_range_re.finditer(text))
    if matches:
        first = matches[0]
        s_h = _parse_hour_token(first.group(1), first.group(2), first.group(3))
        e_h = _parse_hour_token(first.group(4), first.group(5), first.group(6))
        if e_h <= s_h and not first.group(6) and e_h < 12:
            e_h += 12
        if e_h > s_h:
            weekdays = f"{_format_hhmm(first.group(1), first.group(2), first.group(3))}-{e_h:02d}:{int(first.group(5) or 0):02d}"
            start_hour = max(6, min(21, s_h))
            end_hour = max(start_hour + 1, min(23, e_h))
        if len(matches) > 1:
            sec = matches[1]
            se_h = _parse_hour_token(sec.group(4), sec.group(5), sec.group(6))
            ss_h = _parse_hour_token(sec.group(1), sec.group(2), sec.group(3))
            if se_h <= ss_h and not sec.group(6) and se_h < 12:
                se_h += 12
            if se_h > ss_h:
                weekends = f"{ss_h:02d}:{int(sec.group(2) or 0):02d}-{se_h:02d}:{int(sec.group(5) or 0):02d}"

    dur_m = re.search(r"\b(\d{2,3})\s*(?:-|\s)?\s*(?:min|mins|minute|minutes)\b", text, re.IGNORECASE)
    if dur_m:
        parsed_dur = int(dur_m.group(1))
        if 15 <= parsed_dur <= 180:
            duration = parsed_dur

    return weekdays, weekends, start_hour, end_hour, duration


def _extract_phone(text: str, fallback: str) -> str:
    m = re.search(r"(?:\+91[\s-]?)?([6-9]\d{9})\b", re.sub(r"[\s()-]+", "", text))
    if m:
        return f"+91{m.group(1)}"
    m_raw = re.search(r"(\+\d{10,15})", re.sub(r"[\s()-]+", "", text))
    if m_raw:
        return m_raw.group(1)
    safe = (fallback or "").strip()
    return safe if len(safe) >= 5 else "+919000000000"


def _extract_escalation_name(text: str, fallback: str) -> str:
    patterns = [
        r"(?:lead doctor|doctor|escalation|coordinator|manager|owner|contact|head)\s*(?:is|:)?\s*((?:Dr\.?\s+)?[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})",
        r"\b(Dr\.?\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})\b",
    ]
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            candidate = m.group(1).strip()
            if len(candidate) >= 3:
                return candidate
    return fallback.strip() or "Senior Coordinator"


def _extract_persona_and_voice(text: str) -> tuple[str, str, str]:
    low = text.lower()
    agent_name = "Kavya"
    m = re.search(
        r"(?:persona|agent(?:\s+name)?|receptionist)\s+(?:named|called|is)\s+([A-Z][a-z]{2,20})\b",
        text,
    )
    if m:
        agent_name = m.group(1).strip()

    voice = "simran" if "simran" in low else "priya"
    lang = "en-IN"
    if "telugu primary" in low or "only telugu" in low:
        lang = "te-IN"
    elif "hindi primary" in low or "only hindi" in low:
        lang = "hi-IN"
    return agent_name, voice, lang


def _extract_min_budget(text: str) -> int:
    cr_m = re.search(r"(?:min(?:imum)?\s*budget|starting\s*(?:at|from)|₹)\s*([\d.]+)\s*(?:cr|crore|crores)\b", text, re.IGNORECASE)
    if cr_m:
        return int(float(cr_m.group(1)) * 10_000_000)
    l_m = re.search(r"(?:min(?:imum)?\s*budget|starting\s*(?:at|from)|₹)\s*([\d.]+)\s*(?:l|lakh|lakhs)\b", text, re.IGNORECASE)
    if l_m:
        return int(float(l_m.group(1)) * 100_000)
    k_m = re.search(r"(?:min(?:imum)?\s*budget|starting\s*(?:at|from))\s*(?:₹|rs\.?)?\s*([\d,]+)\s*k\b", text, re.IGNORECASE)
    if k_m:
        return int(float(k_m.group(1).replace(",", "")) * 1000)
    return 0


def _extract_offerings(
    text: str,
    client_id: str,
    vertical: Literal["real_estate", "clinic", "service_firm"],
    city: str,
) -> list[PropertyListing]:
    items: list[PropertyListing] = []
    # Match "Offering Name (₹price ...)" or "Offering Name - ₹price ..."
    paren_re = re.compile(
        r"([A-Z][A-Za-z0-9\s/&+-]{2,45}?)\s*\(([^()]{2,45})\)"
    )
    skip_words = {"mon", "tue", "wed", "thu", "fri", "sat", "sun", "ist", "en-in", "te-in", "hi-in"}
    for m in paren_re.finditer(text):
        raw_name = m.group(1).strip(" ,.;:-")
        raw_detail = m.group(2).strip()
        if not raw_name or raw_name.lower() in skip_words:
            continue
        if re.fullmatch(r"\+?\d[\d\s-]{6,}", raw_detail):
            continue
        if any(tok in raw_detail.lower() for tok in ("₹", "rs", "inr", "l", "cr", "k", "free", "on request", "min", "bhk", "sq")):
            items.append(
                PropertyListing(
                    project_id=f"{client_id}-item-{len(items) + 1}",
                    name=raw_name[:80],
                    asset_category=(
                        "consultation"
                        if vertical == "clinic"
                        else ("advisory" if vertical == "service_firm" else "residential")
                    ),
                    locality=city,
                    area_range_sqft="Standard slot" if vertical != "real_estate" else "1500 - 3000 sq ft",
                    price_band_inr=raw_detail[:60],
                    highlights=["Verified offering", "Direct calendar scheduling"],
                )
            )
        if len(items) >= 6:
            break

    if not items:
        sec_m = re.search(
            r"(?:services|offerings|projects|properties|treatments|packages)\s*:\s*([^\n.]+)",
            text,
            re.IGNORECASE,
        )
        if sec_m:
            for part in sec_m.group(1).split(","):
                cleaned = part.strip(" .;:-")
                if len(cleaned) >= 3:
                    items.append(
                        PropertyListing(
                            project_id=f"{client_id}-item-{len(items) + 1}",
                            name=cleaned[:80],
                            asset_category=(
                                "consultation"
                                if vertical == "clinic"
                                else ("advisory" if vertical == "service_firm" else "residential")
                            ),
                            locality=city,
                            area_range_sqft="30 - 45 min slot" if vertical != "real_estate" else "1800 - 3200 sq ft",
                            price_band_inr="Transparent pricing on consultation",
                            highlights=["Verified offering", "Instant appointment booking"],
                        )
                    )
                if len(items) >= 5:
                    break

    if not items:
        defaults = {
            "real_estate": PropertyListing(
                project_id=f"{client_id}-item-1",
                name=f"{city} Flagship Residences",
                asset_category="residential",
                locality=city,
                area_range_sqft="1800 - 3200 sq ft",
                price_band_inr="₹65 Lakhs - ₹1.4 Cr",
                highlights=["RERA approved", "Guided site visit available"],
            ),
            "clinic": PropertyListing(
                project_id=f"{client_id}-item-1",
                name="Specialist Consultation & Checkup",
                asset_category="consultation",
                locality=city,
                area_range_sqft="30 min slot",
                price_band_inr="₹600 - ₹1,500",
                highlights=["Verified specialist", "Instant calendar confirmation"],
            ),
            "service_firm": PropertyListing(
                project_id=f"{client_id}-item-1",
                name="Initial Discovery Consultation",
                asset_category="advisory",
                locality=city,
                area_range_sqft="45 min session",
                price_band_inr="Custom quote after discovery",
                highlights=["Dedicated advisor", "Structured follow-up"],
            ),
        }
        items.append(defaults[vertical])

    return items


def _build_faqs_and_policies(
    prompt: str,
    agency_name: str,
    city: str,
    vertical: str,
    weekdays: str,
    weekends: str,
    failover_name: str,
    items: list[PropertyListing],
) -> tuple[list[FAQItem], list[PlannedKnowledgeDoc], str]:
    low = prompt.lower()
    faqs: list[FAQItem] = [
        FAQItem(
            question="What are your working hours?",
            answer=f"{agency_name} in {city} operates {weekdays} on weekdays and {weekends} on weekends.",
        ),
        FAQItem(
            question="How do I book an appointment or visit?",
            answer=(
                "I can check real-time calendar availability and confirm your slot right away, "
                "with confirmation sent via WhatsApp or SMS."
            ),
        ),
    ]
    policy_lines: list[str] = [
        f"Business: {agency_name} ({city}), hours weekdays {weekdays}, weekends {weekends}.",
        f"Senior escalation contact: {failover_name}.",
    ]
    if "emi" in low:
        faqs.append(
            FAQItem(
                question="Do you offer EMI or installment options?",
                answer="Yes, 0% EMI and structured installment options are available on eligible plans.",
            )
        )
        policy_lines.append("Payment policy: 0% EMI options are available; share exact plan eligibility during consultation.")
    if "no discount" in low or "no-discount" in low or "strict pricing" in low or "fixed price" in low:
        faqs.append(
            FAQItem(
                question="Are discounts available on listed prices?",
                answer="Our pricing is standardized and transparent; any special corporate requests are reviewed only by our senior coordinator.",
            )
        )
        policy_lines.append("Pricing guardrail: Never offer unapproved discounts; escalate pricing negotiations to the senior coordinator.")
    if "rera" in low:
        faqs.append(
            FAQItem(
                question="Are projects RERA approved?",
                answer="Yes, all active projects are RERA registered and documentation is shared during your visit.",
            )
        )
        policy_lines.append("Compliance: Confirm RERA registration only for listed projects; never invent registration numbers.")
    if "parking" in low:
        policy_lines.append("Facility note: Dedicated visitor parking is available at the premises.")
    if "emergency" in low or "urgent" in low:
        policy_lines.append(f"Urgent cases: Prioritize immediate slot check or escalate directly to {failover_name}.")
    if "telugu" in low or "hindi" in low:
        langs = ["English"]
        if "telugu" in low:
            langs.append("Telugu")
        if "hindi" in low:
            langs.append("Hindi")
        policy_lines.append(f"Language support: Seamlessly support {', '.join(langs)} callers.")

    catalog_lines = [
        f"- {it.name} ({it.locality}): {it.area_range_sqft} | {it.price_band_inr} | {', '.join(it.highlights)}"
        for it in items
    ]
    docs = [
        PlannedKnowledgeDoc(
            title=f"{agency_name} Approved Offerings & Pricing",
            source_type="catalogue",
            content_text="\n".join(catalog_lines),
        ),
        PlannedKnowledgeDoc(
            title=f"{agency_name} Receptionist Policies & Guardrails",
            source_type="policy",
            content_text="\n".join(policy_lines),
        ),
    ]
    custom_instructions = sanitize_untrusted_text(
        "\n".join(f"- {line}" for line in policy_lines[2:])
    )
    if vertical == "clinic":
        custom_instructions = (
            f"{custom_instructions}\n- Collect patient concern, preferred doctor/treatment, and preferred day before booking."
        ).strip()
    return faqs[:6], docs, custom_instructions


def _plan_deterministic(
    prompt: str,
    settings: AppSettings,
    *,
    client_id_hint: str | None = None,
    owner_name: str = "",
    owner_phone: str = "",
    owner_email: str = "",
    existing_config: ClientConfig | None = None,
) -> AgentBlueprint:
    clean_prompt = sanitize_untrusted_text(prompt)
    vertical = existing_config.vertical if existing_config else _detect_vertical(clean_prompt)
    city = _extract_city(
        clean_prompt,
        fallback=existing_config.agency.city if existing_config else "Hyderabad",
    )
    agency_name = (
        existing_config.agency.name
        if existing_config and len(clean_prompt.split()) < 8
        else _extract_agency_name(clean_prompt, vertical, city)
    )
    if existing_config:
        target_cid = existing_config.client_id
    elif client_id_hint:
        target_cid = client_id_hint
    else:
        target_cid = _unique_slug(
            agency_name,
            settings.client_configs_dir,
            database_url=settings.database_url,
        )

    weekdays, weekends, start_h, end_h, duration = _extract_hours_and_slots(clean_prompt)
    failover_name = _extract_escalation_name(
        clean_prompt,
        fallback=(
            existing_config.agency.failover_agent_name
            if existing_config
            else (owner_name or "Senior Coordinator")
        ),
    )
    failover_phone = _extract_phone(
        clean_prompt,
        fallback=(
            existing_config.agency.failover_agent_phone
            if existing_config
            else (owner_phone or "+919000000000")
        ),
    )
    persona_name, voice, stt_lang = _extract_persona_and_voice(clean_prompt)
    min_budget = _extract_min_budget(clean_prompt)
    items = _extract_offerings(clean_prompt, target_cid, vertical, city)
    faqs, docs, custom_instructions = _build_faqs_and_policies(
        clean_prompt,
        agency_name,
        city,
        vertical,
        weekdays,
        weekends,
        failover_name,
        items,
    )

    low = clean_prompt.lower()
    workflows = [
        "missed_call_callback",
        "nurture_followup",
        "reschedule_recovery",
        "human_escalation",
    ]
    if "payment" in low or "invoice" in low or "emi" in low:
        workflows.append("payment_reminder")
    if "feedback" in low:
        workflows.append("feedback_collection")

    localities = list(dict.fromkeys([city, *(it.locality for it in items if it.locality)]))
    categories = list(dict.fromkeys(it.asset_category for it in items if it.asset_category))

    notes = [
        f"Classified business vertical as '{vertical}' centered in {city}.",
        f"Configured {len(items)} verified offering(s), {len(faqs)} grounded FAQ(s), and {len(docs)} KB document(s).",
        f"Enabled {len(workflows)} autonomous recovery/escalation policies with {duration}-minute booking slots ({start_h:02d}:00–{end_h:02d}:00).",
    ]

    return AgentBlueprint(
        proposed_client_id=target_cid,
        vertical=vertical,
        agency_name=agency_name,
        city=city,
        timezone="Asia/Kolkata",
        weekdays=weekdays,
        weekends=weekends,
        agent_persona_name=persona_name,
        failover_agent_name=failover_name,
        failover_agent_phone=failover_phone,
        agent_email=owner_email or (existing_config.agency.agent_email if existing_config else ""),
        stt_language=stt_lang,
        tts_voice=voice,
        custom_instructions=custom_instructions,
        min_budget_inr=min_budget,
        target_localities=localities,
        supported_asset_categories=categories,
        supported_timelines=["Immediate", "1-3 months", "3-6 months"],
        inventory=items,
        faqs=faqs,
        knowledge_docs=docs,
        autonomous_workflows=workflows,
        visit_duration_minutes=duration,
        slot_window_start_hour=start_h,
        slot_window_end_hour=end_h,
        whatsapp_enabled="no whatsapp" not in low,
        sms_enabled="no sms" not in low,
        planning_notes=notes,
        planner_mode="deterministic",
    )


def _select_llm_endpoint(settings: AppSettings) -> tuple[str, str, str] | None:
    if settings.groq_api_key.strip():
        return (
            "https://api.groq.com/openai/v1/chat/completions",
            settings.groq_api_key.strip(),
            settings.groq_model.strip() or "llama-3.3-70b-versatile",
        )
    if settings.openai_api_key.strip():
        return (
            "https://api.openai.com/v1/chat/completions",
            settings.openai_api_key.strip(),
            settings.openai_model.strip() or "gpt-4o-mini",
        )
    if settings.sarvam_api_key.strip():
        return (
            "https://api.sarvam.ai/v1/chat/completions",
            settings.sarvam_api_key.strip(),
            settings.sarvam_llm_model.strip() or "sarvam-105b-conversations",
        )
    return None


async def _call_planner_llm(
    prompt: str,
    settings: AppSettings,
) -> dict[str, Any] | None:
    if settings.app_env.lower() == "test":
        return None
    endpoint = _select_llm_endpoint(settings)
    if endpoint is None:
        return None
    url, api_key, model = endpoint
    system_prompt = (
        "You are an autonomous AI Voice Receptionist Architect. "
        "Convert the user's business prompt into a strict JSON object with keys: "
        "vertical ('real_estate'|'clinic'|'service_firm'), agency_name, city, weekdays (HH:MM-HH:MM), "
        "weekends (HH:MM-HH:MM), agent_persona_name, failover_agent_name, failover_agent_phone, "
        "stt_language ('en-IN'|'te-IN'|'hi-IN'), tts_voice ('priya'|'simran'), custom_instructions, "
        "min_budget_inr (int), target_localities (list[str]), supported_asset_categories (list[str]), "
        "supported_timelines (list[str]), inventory (list of {project_id,name,asset_category,locality,"
        "area_range_sqft,price_band_inr,highlights}), faqs (list of {question,answer}), "
        "knowledge_docs (list of {title,source_type,content_text}), autonomous_workflows (list[str]), "
        "visit_duration_minutes (int 15..180), slot_window_start_hour (int 0..22), "
        "slot_window_end_hour (int 1..23), whatsapp_enabled (bool), sms_enabled (bool), "
        "planning_notes (list[str]). Return JSON ONLY."
    )
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            url,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "temperature": 0.2,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": prompt},
                ],
            },
        )
        resp.raise_for_status()
        data = resp.json()
        raw_content = data["choices"][0]["message"]["content"].strip()
        if raw_content.startswith("```"):
            raw_content = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_content, flags=re.DOTALL).strip()
        return json.loads(raw_content)


def _normalize_llm_blueprint(
    raw: dict[str, Any],
    fallback: AgentBlueprint,
) -> AgentBlueprint:
    merged = fallback.model_dump()
    for key in (
        "vertical",
        "agency_name",
        "city",
        "weekdays",
        "weekends",
        "agent_persona_name",
        "failover_agent_name",
        "failover_agent_phone",
        "stt_language",
        "tts_voice",
        "custom_instructions",
        "min_budget_inr",
        "target_localities",
        "supported_asset_categories",
        "supported_timelines",
        "inventory",
        "faqs",
        "knowledge_docs",
        "autonomous_workflows",
        "visit_duration_minutes",
        "slot_window_start_hour",
        "slot_window_end_hour",
        "whatsapp_enabled",
        "sms_enabled",
        "planning_notes",
    ):
        if key in raw and raw[key] not in (None, "", []):
            merged[key] = raw[key]

    merged["proposed_client_id"] = fallback.proposed_client_id
    merged["planner_mode"] = "llm"
    merged["custom_instructions"] = sanitize_untrusted_text(str(merged.get("custom_instructions", "")))
    if int(merged.get("slot_window_end_hour", 18)) <= int(merged.get("slot_window_start_hour", 10)):
        merged["slot_window_start_hour"] = 9
        merged["slot_window_end_hour"] = 18
    valid_wfs = [wf for wf in merged.get("autonomous_workflows", []) if wf in WORKFLOW_REGISTRY]
    merged["autonomous_workflows"] = valid_wfs or fallback.autonomous_workflows
    return AgentBlueprint.model_validate(merged)


async def plan_agent_from_prompt(
    prompt: str,
    settings: AppSettings,
    *,
    client_id_hint: str | None = None,
    owner_name: str = "",
    owner_phone: str = "",
    owner_email: str = "",
    existing_config: ClientConfig | None = None,
) -> AgentBlueprint:
    """Plan an AgentBlueprint autonomously via LLM when available, with deterministic fallback."""
    deterministic = _plan_deterministic(
        prompt,
        settings,
        client_id_hint=client_id_hint,
        owner_name=owner_name,
        owner_phone=owner_phone,
        owner_email=owner_email,
        existing_config=existing_config,
    )
    try:
        raw_llm = await _call_planner_llm(prompt, settings)
        if isinstance(raw_llm, dict):
            return _normalize_llm_blueprint(raw_llm, deterministic)
    except Exception as exc:  # noqa: BLE001 - resilient fallback
        logger.warning("LLM planner unavailable or returned invalid payload; using deterministic planner: %s", exc)
    return deterministic


def _blueprint_to_client_config(
    blueprint: AgentBlueprint,
    settings: AppSettings,
    *,
    existing_config: ClientConfig | None = None,
) -> ClientConfig:
    base_voice = existing_config.voice_pipeline if existing_config else VoicePipelineProfile(
        stt_provider=settings.stt_provider if settings.stt_provider in {"deepgram", "groq", "sarvam"} else "deepgram",
        llm_provider=settings.llm_provider if settings.llm_provider in {"sarvam", "groq", "openai"} else "groq",
        llm_model=settings.groq_model or "llama-3.3-70b-versatile",
        tts_provider=settings.tts_provider if settings.tts_provider in {"sarvam", "cartesia", "elevenlabs", "deepgram"} else "sarvam",
    )
    voice_profile = base_voice.model_copy(
        update={
            "stt_language": blueprint.stt_language,
            "tts_language": blueprint.stt_language,
            "tts_voice": blueprint.tts_voice,
        }
    )
    base_integrations = existing_config.integrations if existing_config else ClientIntegrations()
    integrations = base_integrations.model_copy(
        update={
            "visit_duration_minutes": blueprint.visit_duration_minutes,
            "slot_window_start_hour": blueprint.slot_window_start_hour,
            "slot_window_end_hour": max(
                blueprint.slot_window_start_hour + 1, blueprint.slot_window_end_hour
            ),
            "whatsapp_enabled": blueprint.whatsapp_enabled,
            "sms_enabled": blueprint.sms_enabled,
        }
    )
    return ClientConfig(
        version=existing_config.version if existing_config else "1.0",
        client_id=blueprint.proposed_client_id,
        vertical=blueprint.vertical,
        agency=AgencyProfile(
            name=blueprint.agency_name,
            city=blueprint.city,
            timezone=blueprint.timezone,
            operating_hours=OperatingHours(
                weekdays=blueprint.weekdays,
                weekends=blueprint.weekends,
            ),
            failover_agent_name=blueprint.failover_agent_name,
            failover_agent_phone=blueprint.failover_agent_phone,
            agent_email=blueprint.agent_email,
            agent_name=blueprint.agent_persona_name,
        ),
        voice_pipeline=voice_profile,
        qualification=QualificationRules(
            min_budget_inr=blueprint.min_budget_inr,
            target_localities=blueprint.target_localities,
            supported_asset_categories=blueprint.supported_asset_categories,
            supported_timelines=blueprint.supported_timelines,
        ),
        inventory=blueprint.inventory,
        faqs=blueprint.faqs,
        integrations=integrations,
        custom_instructions=blueprint.custom_instructions,
        autonomous_workflows=blueprint.autonomous_workflows,
    )


def _auto_repair_config(config: ClientConfig, eval_result: dict[str, Any]) -> tuple[ClientConfig, list[str]]:
    repairs: list[str] = []
    updated = config
    if not updated.agency.name.strip():
        updated = updated.model_copy(
            update={"agency": updated.agency.model_copy(update={"name": "iReceptionist Desk"})}
        )
        repairs.append("Restored non-empty agency name.")
    if not updated.inventory:
        updated = updated.model_copy(
            update={
                "inventory": [
                    PropertyListing(
                        project_id=f"{updated.client_id}-item-1",
                        name=f"{updated.agency.name} Primary Consultation",
                        asset_category="consultation",
                        locality=updated.agency.city,
                        area_range_sqft="30 min slot",
                        price_band_inr="Standard fee",
                        highlights=["Verified offering"],
                    )
                ]
            }
        )
        repairs.append("Added default grounded offering to inventory.")
    if updated.integrations.slot_window_end_hour <= updated.integrations.slot_window_start_hour:
        updated = updated.model_copy(
            update={
                "integrations": updated.integrations.model_copy(
                    update={"slot_window_start_hour": 9, "slot_window_end_hour": 18}
                )
            }
        )
        repairs.append("Fixed calendar slot window to 09:00–18:00.")
    if not updated.faqs:
        updated = updated.model_copy(
            update={
                "faqs": [
                    FAQItem(
                        question="What are your working hours?",
                        answer=f"We operate {updated.agency.operating_hours.weekdays} on weekdays.",
                    )
                ]
            }
        )
        repairs.append("Added default grounded FAQ.")
    return updated, repairs


async def execute_blueprint_autonomously(
    *,
    run_id: str,
    prompt: str,
    blueprint: AgentBlueprint,
    settings: AppSettings,
    kb_storage: KnowledgeStorage,
    eval_storage: EvaluationStorage,
    auth_store: AuthStorage,
    user_id: str | None = None,
    is_new_workspace: bool = True,
    existing_config: ClientConfig | None = None,
    prior_steps: list[PlanStepResult] | None = None,
) -> PromptToAgentRunRecord:
    """Execute every planned step autonomously: config, KB, policies, evals (+repair), and launch."""
    steps = list(prior_steps or [])

    # Step 3: Provision tenant config & ownership
    t0 = time.perf_counter()
    config = _blueprint_to_client_config(blueprint, settings, existing_config=existing_config)
    validate_unique_did(config, settings.client_configs_dir, database_url=settings.database_url)
    save_client_config(config, settings.client_configs_dir, database_url=settings.database_url)
    if is_new_workspace and user_id:
        auth_store.upsert_membership(user_id=user_id, client_id=config.client_id, role="client_owner")
    steps.append(
        PlanStepResult(
            step_id="provision_config",
            title="Provision Tenant & Voice Config",
            description="Write validated ClientConfig, voice pipeline, offerings, FAQs, and workspace ownership.",
            status="completed",
            duration_ms=round((time.perf_counter() - t0) * 1000, 2),
            output_summary=(
                f"{'Created' if is_new_workspace else 'Updated'} workspace '{config.client_id}' "
                f"({config.vertical}) with {len(config.inventory)} offering(s) and persona '{config.agency.agent_name}'."
            ),
            artifacts={"client_id": config.client_id, "is_new_workspace": is_new_workspace},
        )
    )

    # Step 4: Seed & auto-approve grounded Knowledge Base documents
    t0 = time.perf_counter()
    ingested_ids: list[str] = []
    approved_count = 0
    flagged_count = 0
    for kb_doc in blueprint.knowledge_docs:
        sanitized_content = sanitize_untrusted_text(kb_doc.content_text)
        flags = detect_prompt_injection_signals(sanitized_content)
        doc, _contradictions = kb_storage.ingest_document(
            client_id=config.client_id,
            title=kb_doc.title,
            source_type=kb_doc.source_type,
            source_ref="autonomous_prompt_builder",
            content_text=sanitized_content,
        )
        ingested_ids.append(doc.id)
        if flags:
            flagged_count += 1
        else:
            kb_storage.approve_document(
                client_id=config.client_id,
                document_id=doc.id,
                approver_user_id=user_id,
                allow_flagged=False,
            )
            approved_count += 1
    steps.append(
        PlanStepResult(
            step_id="seed_knowledge_base",
            title="Seed & Approve Knowledge Base",
            description="Sanitize, ingest, and approve grounded offerings & policy documents for voice RAG.",
            status="completed",
            duration_ms=round((time.perf_counter() - t0) * 1000, 2),
            output_summary=f"Ingested {len(ingested_ids)} doc(s), auto-approved {approved_count}, flagged {flagged_count}.",
            artifacts={"document_ids": ingested_ids, "approved_count": approved_count},
        )
    )

    # Step 5: Verify & bind autonomous recovery / escalation policies
    t0 = time.perf_counter()
    verified_policies: list[dict[str, Any]] = []
    for wf_type in config.autonomous_workflows:
        if wf_type not in WORKFLOW_REGISTRY:
            continue
        try:
            decision = evaluate_action_policy(
                StructuredActionProposal(
                    workflow_type=wf_type,
                    proposed_by="ai_assistant",
                    rationale="Validate autonomous tenant workflow capability.",
                    payload={"channel": "whatsapp" if config.integrations.whatsapp_enabled else "sms"},
                )
            )
            verified_policies.append(
                {
                    "workflow_type": wf_type,
                    "tier": decision.spec.action_tier,
                    "requires_approval": decision.requires_approval,
                }
            )
        except PolicyViolationError:
            continue
    steps.append(
        PlanStepResult(
            step_id="configure_recovery_policies",
            title="Configure Autonomous Recovery Policies",
            description="Bind policy-guarded callback, nurture, reschedule, and escalation workflows.",
            status="completed",
            duration_ms=round((time.perf_counter() - t0) * 1000, 2),
            output_summary=f"Verified {len(verified_policies)} capability-bounded autonomous workflow policy(ies).",
            artifacts={"policies": verified_policies},
        )
    )

    # Step 6: Run Digital Twin Safety & Grounding Evaluations (with autonomous self-repair!)
    t0 = time.perf_counter()
    eval_result = run_tenant_digital_twin_eval(config, dataset_version="auto-v1")
    step_status: Literal["completed", "repaired", "failed"] = "completed"
    repairs: list[str] = []
    if not eval_result["deployment_allowed"]:
        repaired_cfg, repairs = _auto_repair_config(config, eval_result)
        if repairs:
            config = repaired_cfg
            save_client_config(config, settings.client_configs_dir, database_url=settings.database_url)
            eval_result = run_tenant_digital_twin_eval(config, dataset_version="auto-v1-repaired")
            step_status = "repaired" if eval_result["deployment_allowed"] else "failed"
        else:
            step_status = "failed"

    saved_eval = eval_storage.save_run(
        client_id=config.client_id,
        dataset_version=eval_result["dataset_version"],
        agent_version=eval_result["agent_version"],
        deployment_allowed=eval_result["deployment_allowed"],
        passed_scenarios=eval_result["passed_scenarios"],
        total_scenarios=eval_result["total_scenarios"],
        critical_failures=eval_result["critical_failures"],
        summary=eval_result["summary"],
        scenarios=eval_result["scenarios"],
        executed_by_user_id=user_id,
    )
    steps.append(
        PlanStepResult(
            step_id="run_digital_twin_evals",
            title="Run Digital Twin Safety Evals",
            description="Execute synthetic grounding, qualification, calendar, and isolation scenarios with self-repair.",
            status=step_status,
            duration_ms=round((time.perf_counter() - t0) * 1000, 2),
            output_summary=(
                f"Passed {eval_result['passed_scenarios']}/{eval_result['total_scenarios']} scenarios "
                f"(deployment_allowed={eval_result['deployment_allowed']})"
                + (f"; auto-repaired: {', '.join(repairs)}" if repairs else "")
            ),
            artifacts={"evaluation_id": saved_eval.id, "repairs": repairs},
        )
    )

    # Step 7: Activate Live Voice Agent & Audit Log
    t0 = time.perf_counter()
    agent_version = compute_agent_version(config)
    instructions_preview = build_agent_instructions(config)
    auth_store.log_security_event(
        event_type="agent.prompt_to_agent_launched",
        client_id=config.client_id,
        actor_user_id=user_id,
        detail={
            "run_id": run_id,
            "agent_version": agent_version,
            "planner_mode": blueprint.planner_mode,
            "deployment_allowed": eval_result["deployment_allowed"],
        },
    )
    steps.append(
        PlanStepResult(
            step_id="activate_agent",
            title="Activate Live Voice Agent",
            description="Compile deterministic runtime instructions, register agent version, and publish portal & demo links.",
            status="completed" if eval_result["deployment_allowed"] else "failed",
            duration_ms=round((time.perf_counter() - t0) * 1000, 2),
            output_summary=f"Agent version {agent_version} active on /demo/{config.client_id} and /client/{config.client_id}.",
            artifacts={"agent_version": agent_version},
        )
    )

    return PromptToAgentRunRecord(
        run_id=run_id,
        client_id=config.client_id,
        prompt=prompt,
        status="live" if eval_result["deployment_allowed"] else "failed",
        planner_mode=blueprint.planner_mode,
        blueprint=blueprint,
        steps=steps,
        evaluation=eval_result,
        agent_version=agent_version,
        instructions_preview=instructions_preview,
        created_by_user_id=user_id,
        created_at=datetime.now(UTC).isoformat(),
        completed_at=datetime.now(UTC).isoformat(),
        links={
            "portal": f"/client/{config.client_id}",
            "voice_demo": f"/demo/{config.client_id}",
            "public_booking": f"/book/{config.client_id}",
        },
    )


async def run_autonomous_prompt_to_agent(
    *,
    request: PromptToAgentRequest,
    settings: AppSettings,
    kb_storage: KnowledgeStorage,
    eval_storage: EvaluationStorage,
    auth_store: AuthStorage,
    user_id: str | None = None,
) -> PromptToAgentRunRecord:
    """Plan and optionally autonomously execute a complete Prompt-to-Agent build."""
    run_id = str(uuid4())
    existing_config: ClientConfig | None = None
    is_new = True
    if request.client_id:
        try:
            existing_config = load_client_config(
                request.client_id,
                settings.client_configs_dir,
                database_url=settings.database_url,
            )
            is_new = False
        except ClientConfigNotFoundError:
            is_new = True

    steps: list[PlanStepResult] = []
    t_analyze = time.perf_counter()
    clean_prompt = sanitize_untrusted_text(request.prompt)
    if len(clean_prompt) < 10:
        raise ValueError("Prompt is too short or empty after sanitization.")
    steps.append(
        PlanStepResult(
            step_id="analyze_prompt",
            title="Analyze Prompt & Intent",
            description="Sanitize input prompt, resolve tenant target, and inspect domain requirements.",
            status="completed",
            duration_ms=round((time.perf_counter() - t_analyze) * 1000, 2),
            output_summary=(
                f"Target: {'existing workspace ' + request.client_id if not is_new and request.client_id else 'new workspace'} "
                f"({len(clean_prompt)} chars)."
            ),
        )
    )

    t_plan = time.perf_counter()
    blueprint = await plan_agent_from_prompt(
        clean_prompt,
        settings,
        client_id_hint=request.client_id,
        owner_name=request.owner_name,
        owner_phone=request.owner_phone,
        owner_email=request.owner_email,
        existing_config=existing_config,
    )
    steps.append(
        PlanStepResult(
            step_id="design_architecture",
            title="Architect Agent Blueprint",
            description="Generate vertical, persona, voice pipeline, offerings, FAQs, KB docs, and workflow plan.",
            status="completed",
            duration_ms=round((time.perf_counter() - t_plan) * 1000, 2),
            output_summary=(
                f"Planned '{blueprint.agency_name}' ({blueprint.vertical}) via {blueprint.planner_mode} planner."
            ),
            artifacts={
                "proposed_client_id": blueprint.proposed_client_id,
                "planner_mode": blueprint.planner_mode,
            },
        )
    )

    if not request.auto_execute:
        planned_steps = [
            *steps,
            PlanStepResult(
                step_id="provision_config",
                title="Provision Tenant & Voice Config",
                description="Write validated ClientConfig, voice pipeline, offerings, FAQs, and workspace ownership.",
                status="planned",
            ),
            PlanStepResult(
                step_id="seed_knowledge_base",
                title="Seed & Approve Knowledge Base",
                description="Sanitize, ingest, and approve grounded offerings & policy documents for voice RAG.",
                status="planned",
            ),
            PlanStepResult(
                step_id="configure_recovery_policies",
                title="Configure Autonomous Recovery Policies",
                description="Bind policy-guarded callback, nurture, reschedule, and escalation workflows.",
                status="planned",
            ),
            PlanStepResult(
                step_id="run_digital_twin_evals",
                title="Run Digital Twin Safety Evals",
                description="Execute synthetic grounding, qualification, calendar, and isolation scenarios with self-repair.",
                status="planned",
            ),
            PlanStepResult(
                step_id="activate_agent",
                title="Activate Live Voice Agent",
                description="Compile deterministic runtime instructions, register agent version, and publish portal & demo links.",
                status="planned",
            ),
        ]
        return PromptToAgentRunRecord(
            run_id=run_id,
            client_id=blueprint.proposed_client_id,
            prompt=request.prompt,
            status="planned",
            planner_mode=blueprint.planner_mode,
            blueprint=blueprint,
            steps=planned_steps,
            created_by_user_id=user_id,
            created_at=datetime.now(UTC).isoformat(),
            links={},
        )

    return await execute_blueprint_autonomously(
        run_id=run_id,
        prompt=request.prompt,
        blueprint=blueprint,
        settings=settings,
        kb_storage=kb_storage,
        eval_storage=eval_storage,
        auth_store=auth_store,
        user_id=user_id,
        is_new_workspace=is_new,
        existing_config=existing_config,
        prior_steps=steps,
    )
