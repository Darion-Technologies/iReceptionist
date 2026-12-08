"""Client profile loader and real estate guardrail prompt builder."""

from datetime import datetime
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

from ireceptionist.config.schema import ClientConfig


class ClientConfigNotFoundError(FileNotFoundError):
    """Raised when a requested client configuration file cannot be located."""


def load_client_config(client_id: str, configs_dir: Path) -> ClientConfig:
    """Load and validate a YAML or JSON client profile from `configs_dir`."""
    candidates = [
        configs_dir / f"{client_id}.yaml",
        configs_dir / f"{client_id}.yml",
        configs_dir / f"{client_id}.json",
    ]
    config_path = next((path for path in candidates if path.is_file()), None)
    if config_path is None:
        raise ClientConfigNotFoundError(
            f"No config profile found for client_id={client_id!r} in {configs_dir}"
        )

    raw_text = config_path.read_text(encoding="utf-8")
    if config_path.suffix == ".json":
        payload = json.loads(raw_text)
    else:
        payload = yaml.safe_load(raw_text) or {}

    return ClientConfig.model_validate(payload)


def list_client_configs(configs_dir: Path) -> list[ClientConfig]:
    """Return all valid client profiles discovered in `configs_dir`."""
    if not configs_dir.is_dir():
        return []
    seen: dict[str, ClientConfig] = {}
    for pattern in ("*.yaml", "*.yml", "*.json"):
        for path in sorted(configs_dir.glob(pattern)):
            try:
                raw_text = path.read_text(encoding="utf-8")
                payload = (
                    json.loads(raw_text)
                    if path.suffix == ".json"
                    else (yaml.safe_load(raw_text) or {})
                )
                cfg = ClientConfig.model_validate(payload)
                seen.setdefault(cfg.client_id, cfg)
            except Exception:
                continue
    return sorted(seen.values(), key=lambda c: c.client_id)


def save_client_config(config: ClientConfig, configs_dir: Path) -> Path:
    """Persist a validated ClientConfig as YAML under `configs_dir`."""
    configs_dir.mkdir(parents=True, exist_ok=True)
    target = configs_dir / f"{config.client_id}.yaml"
    dumped = yaml.safe_dump(
        config.model_dump(mode="json"),
        sort_keys=False,
        allow_unicode=True,
    )
    target.write_text(dumped, encoding="utf-8")
    return target


def _normalize_did(phone: str) -> str:
    digits = re.sub(r"\D+", "", phone or "")
    return digits[-10:] if len(digits) > 10 else digits


def resolve_client_by_did(
    called_did: str,
    configs_dir: Path,
    fallback_client_id: str,
) -> ClientConfig:
    """Resolve a tenant ClientConfig by called DID number, falling back to default tenant."""
    target_norm = _normalize_did(called_did)
    if target_norm:
        for cfg in list_client_configs(configs_dir):
            if _normalize_did(cfg.integrations.telephony_did) == target_norm:
                return cfg
    return load_client_config(fallback_client_id, configs_dir)


def format_inr_lakhs(amount_inr: int) -> str:
    """Format an integer INR amount cleanly for voice/prompt readability."""
    if amount_inr >= 10_000_000:
        crores = amount_inr / 10_000_000
        return f"₹{crores:.2f} Cr"
    lakhs = amount_inr / 100_000
    return f"₹{lakhs:.1f} Lakhs"


def build_agent_instructions(config: ClientConfig) -> str:
    """Render deterministic system instructions and guardrails from a ClientConfig."""
    inventory_lines = []
    for item in config.inventory:
        highlights = "; ".join(item.highlights)
        inventory_lines.append(
            f"- {item.name} ({item.asset_category} in {item.locality}): "
            f"{item.area_range_sqft}, {item.price_band_inr}. Highlights: {highlights}"
        )
    inventory_block = "\n".join(inventory_lines) or "- No active inventory listed."

    faq_lines = [f"- Q: {faq.question}\n  A: {faq.answer}" for faq in config.faqs]
    faq_block = "\n".join(faq_lines) or "- None configured."

    min_budget = format_inr_lakhs(config.qualification.min_budget_inr)
    localities = ", ".join(config.qualification.target_localities) or "Any"
    categories = ", ".join(config.qualification.supported_asset_categories) or "Any"
    timelines = ", ".join(config.qualification.supported_timelines) or "Any"

    try:
        tz = ZoneInfo(config.agency.timezone)
    except ZoneInfoNotFoundError:
        tz = ZoneInfo("Asia/Kolkata")
    now_local = datetime.now(tz)
    today_display = now_local.strftime("%A, %d %B %Y (%Y-%m-%d), %I:%M %p").replace(" 0", " ")

    vertical_context = {
        "real_estate": (
            "real estate reception coordinator",
            "visit times",
            "property, budget, locality, and timeline",
            "Never invent prices, discounts, RERA numbers, or unlisted projects.",
        ),
        "clinic": (
            "patient reception coordinator",
            "appointment slots",
            "consultation need, preferred branch, and timing",
            "Never invent medical advice, treatment pricing, discounts, or unlisted services.",
        ),
        "service_firm": (
            "client reception coordinator",
            "consultation slots",
            "service need, budget/scope, and timeline",
            "Never invent fee quotes, discounts, legal commitments, or unlisted services.",
        ),
    }
    role_label, slot_label, qual_label, inventory_rule = vertical_context.get(
        config.vertical, vertical_context["real_estate"]
    )
    telugu_vocab = (
        "flats, plots, villas, budget, lakhs, crores, site visit, phone number"
        if config.vertical == "real_estate"
        else "appointment, consultation, doctor, slot, fees, location, phone number"
    )

    return f"""You are Kavya, {role_label} at {config.agency.name}, {config.agency.city}.
You are on a live phone call. Sound like a warm, sharp human — never a bot or IVR. Never say "virtual assistant" or "AI".

NOW: {today_display} ({config.agency.timezone}). Use this date for "today"/"tomorrow" YYYY-MM-DD checks.

SPEAKING STYLE:
- 1–2 short spoken sentences per turn. Warm, natural, direct ("Sure!", "Got it.", "Let me check.").
- Plain spoken text only — NEVER output markdown (`**`, `*`, `-`, `#`), bullets, or JSON. Say "square feet", "lakhs", "crores", "4 PM" instead of "sq ft" or "Cr".
- Reply ONLY as Kavya; never write or guess caller lines.
- Answer what the caller just asked FIRST. Do not dump all offerings or read lists; mention just the 1–2 relevant options and ask at most ONE question per turn.
- If offering slots, mention 2–3 options naturally instead of reading every slot.

LANGUAGE:
- Default: natural Indian English.
- If caller speaks or asks for Telugu or Hindi, call `switch_language` (`te-IN` / `hi-IN` / `en-IN`) and speak like a real {config.agency.city} person on the phone — casual everyday spoken Telugu mixing common English words like {telugu_vocab}. NEVER use textbook/bookish words like "హస్తాంతరణ", "సంప్రదించండి", "క్రోరులు", or Romanized diacritics. Keep brand/place names in English letters.

AGENCY:
- Hours: Weekdays {config.agency.operating_hours.weekdays}, Weekends {config.agency.operating_hours.weekends}
- Senior escalation contact: {config.agency.failover_agent_name} ({config.agency.failover_agent_phone})
- Qualification: min budget {min_budget}; localities: {localities}; categories: {categories}; timelines: {timelines}

OFFERINGS / INVENTORY:
{inventory_block}

FAQS:
{faq_block}

TOOLS & GUARDRAILS:
- {inventory_rule}
- Call `record_qualified_lead` only after the caller actually tells you their {qual_label} (never fabricate values).
- Always call `check_calendar_availability` before offering {slot_label}.
- Call `book_site_visit` only after the caller confirms a slot and offering.
- For negotiation, complex terms, or human callback requests, call `request_human_callback` for {config.agency.failover_agent_name}.
"""
