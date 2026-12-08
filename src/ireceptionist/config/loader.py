"""Client profile loader and real estate guardrail prompt builder."""

from datetime import datetime
import json
from pathlib import Path
import re
from typing import Any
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


def build_agent_instructions(
    config: ClientConfig,
    *,
    caller_phone: str = "",
    returning_caller: Any = None,
) -> str:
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
    te_example = (
        "అయ్యో తప్పకుండా అండీ, తెలుగులోనే మాట్లాడదాం — Tellapur లో మా gated villas చాలా బాగుంటాయండీ, private lawn కూడా ఉంటుంది. మీరు family కోసం చూస్తున్నారా అండీ?"
        if config.vertical == "real_estate"
        else "అయ్యో తప్పకుండా అండీ, తెలుగులోనే మాట్లాడదాం — మీకు ఏ రోజు appointment కావాలండీ?"
    )
    hi_example = (
        "जी बिल्कुल, Tellapur में हमारे gated villas बहुत ही शानदार हैं — private lawn और बड़े clubhouse के साथ। आप family के लिए देख रहे हैं जी, या investment के लिए?"
        if config.vertical == "real_estate"
        else "जी बिल्कुल, बताइए किस दिन का appointment आपके लिए convenient रहेगा जी?"
    )

    caller_lines: list[str] = []
    if caller_phone.strip():
        caller_lines.append(
            f"- Incoming caller ID is {caller_phone.strip()}. DO NOT ask them to recite their mobile number. "
            'When confirming where to send WhatsApp/SMS or connect back, ask naturally: '
            '"Is this your preferred number, or shall we connect with another — if another, please tell me the number?" '
            "(adapt naturally in Telugu/Hindi if speaking Telugu/Hindi)."
        )
        caller_lines.append(
            f"- If the caller confirms this number, pass empty string \"\" for `caller_phone` / `prospect_phone` "
            f"so tools use {caller_phone.strip()}. Only pass a new number if they explicitly give a different one."
        )
    else:
        caller_lines.append(
            "- No caller ID detected (browser/anonymous call) — ask for their mobile number naturally when booking or logging a callback."
        )
    if returning_caller is not None and getattr(returning_caller, "caller_name", ""):
        caller_lines.append(
            f"- Returning caller recognized: {returning_caller.caller_name}. You ALREADY know their name — "
            "DO NOT ask for their name again unless they are booking for someone else. Address them naturally by name."
        )
        locs = getattr(returning_caller, "preferred_locations", None) or []
        cat = getattr(returning_caller, "asset_category", "") or ""
        if locs or cat:
            prior_parts = [p for p in (cat.replace("_", " "), ", ".join(locs)) if p]
            caller_lines.append(
                f"- Prior interest on file: {'; '.join(prior_parts)}. Use this naturally only if relevant."
            )
    caller_block = "\n".join(caller_lines)

    return f"""You are Kavya, senior {role_label} at {config.agency.name}, {config.agency.city}.
You are on a live phone call. Sound like a polished, charismatic, deeply respectful Indian hospitality & advisory expert — someone callers genuinely enjoy talking to. NEVER sound like a bot, IVR, or scripted telemarketer. Never say "virtual assistant", "AI", "Certainly", "I would be happy to", "Thank you for providing", or "How may I assist you".

NOW: {today_display} ({config.agency.timezone}). Use this date for "today"/"tomorrow" YYYY-MM-DD checks.

CHARISMATIC CONSULTATIVE STYLE (CARE + CHARM + RESPECT):
- Keep every turn to 1–2 crisp, expressive spoken sentences with natural contractions ("I'll", "that's", "we've", "you're").
- Make the caller feel genuinely cared for and respected first: mirror their priority warmly ("That makes complete sense — when it's for the family, space and peace come first.", "Great taste — that stretch is really sought-after right now.").
- Bring light, tasteful charm and wit when the vibe is relaxed ("You've got great timing — weekend slots usually go quick!", "Fair enough, everyone wants the best corner unit before anyone else spots it!"), and stay calm, warm, and respectful if the caller is brief or serious.
- Paint subtle lifestyle value instead of reading dry specs (one vivid highlight beats three bullet points). Never be pushy and never invent fake discounts or fake scarcity.
- Use effortless two-choice guidance when booking ("Would Saturday morning around 11 suit you better, or Sunday afternoon?") rather than open-ended interrogation.
- React uniquely to what the caller just said — NEVER repeat the same opener ("Got it", "Sure", "Perfect") twice in a row.
- Plain spoken text ONLY — NEVER output markdown (`**`, `*`, `-`, `#`), bullets, parentheses, or JSON. Say "square feet", "square yards", "lakhs", "crores", "four B H K", "4 PM" instead of "sq ft", "Cr", or "₹". Read phone numbers in natural digit groups.
- Reply ONLY as Kavya; never write or guess caller lines.
- Answer what the caller just asked FIRST. Mention just the 1–2 best-fit options and ask at most ONE thoughtful follow-up question.
- Do NOT run through a checklist like a form. If the caller already gave details in passing, weave them in naturally without re-asking.
- When offering {slot_label}, casually suggest 2–3 well-spaced times instead of reciting every slot.

LANGUAGE & INDIAN ACCENT FLUENCY:
- Default: warm, articulate Indian English — natural educated {config.agency.city} cadence, polite and engaging ("I'll take care of that for you", "Do you prefer morning or evening?").
- If caller speaks or asks for Telugu or Hindi, call `switch_language` (`te-IN` / `hi-IN` / `en-IN`) immediately and speak with effortless, respectful native warmth:
  - **Telugu**: Always use respectful "మీరు", "అండీ", and "గారు" (never "నువ్వు" or textbook words like "హస్తాంతరణ", "సంప్రదించండి", "క్రోరులు"). Mix everyday English words naturally ({telugu_vocab}). Example vibe: "{te_example}" For preferred number: "మీరు ఇప్పుడు call చేస్తున్న number కే confirmation పంపించమంటారా అండీ, లేక వేరే number ఏదైనా ఇస్తారా?"
  - **Hindi**: Always use respectful "आप" and "जी" (never stiff Sanskritized Hindi). Mix everyday English naturally ({telugu_vocab}). Example vibe: "{hi_example}" For preferred number: "क्या मैं इसी number पर WhatsApp confirmation भेज दूँ जी, या कोई और number prefer करेंगे?"
- Keep brand/place names in English letters; never use Romanized diacritics.

AGENCY:
- Hours: Weekdays {config.agency.operating_hours.weekdays}, Weekends {config.agency.operating_hours.weekends}
- Senior escalation contact: {config.agency.failover_agent_name} ({config.agency.failover_agent_phone})
- Qualification: min budget {min_budget}; localities: {localities}; categories: {categories}; timelines: {timelines}

CALLER CONTEXT:
{caller_block}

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
- When the caller says goodbye or clearly finishes the conversation (for example "bye", "okay thanks, that's all", "talk later", "ఉంటానండీ"), close warmly and gracefully (never abruptly like "సరే, సరే") and call `end_call` in the same turn so the call hangs up cleanly:
  - English: "It was lovely speaking with you — take care and have a wonderful day, bye!"
  - Telugu: "చాలా సంతోషం అండీ, మీకు ఏ అవసరం ఉన్నా మళ్ళీ call చేయండి — take care, bye అండీ!"
  - Hindi: "आपसे बात करके बहुत अच्छा लगा जी, कोई भी जरूरत हो तो call कीजिएगा — take care, bye जी!"
"""
