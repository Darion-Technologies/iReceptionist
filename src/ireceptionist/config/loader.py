"""Client profile loader and real estate guardrail prompt builder."""

import json
import logging
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import psycopg
import yaml
from psycopg.rows import dict_row

from ireceptionist.config.schema import ClientConfig
from ireceptionist.integrations.pg_pool import pg_connection

logger = logging.getLogger(__name__)

_CONFIG_CACHE_TTL = 30.0
_CONFIG_CACHE_LOCK = threading.Lock()
_TENANT_CACHE: dict[tuple[str, str], tuple[float, ClientConfig]] = {}
_TENANT_LIST_CACHE: dict[str, tuple[float, list[ClientConfig]]] = {}


def clear_client_config_cache(database_url: str | None = None) -> None:
    """Invalidate cached DB-backed tenant configs for `database_url` (or all)."""
    with _CONFIG_CACHE_LOCK:
        if database_url is None:
            _TENANT_CACHE.clear()
            _TENANT_LIST_CACHE.clear()
            return
        dsn = database_url.strip()
        _TENANT_LIST_CACHE.pop(dsn, None)
        stale = [k for k in _TENANT_CACHE if k[0] == dsn]
        for k in stale:
            _TENANT_CACHE.pop(k, None)


class ClientConfigNotFoundError(FileNotFoundError):
    """Raised when a requested client configuration file cannot be located."""


class UnknownDIDError(ClientConfigNotFoundError):
    """Raised when an inbound DID does not map to any configured tenant."""


class DuplicateDIDError(ValueError):
    """Raised when two or more tenants claim the same normalized telephony DID."""


def _load_file_config(client_id: str, configs_dir: Path) -> ClientConfig:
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


def load_client_config(
    client_id: str,
    configs_dir: Path,
    *,
    database_url: str = "",
) -> ClientConfig:
    """Load and validate a client profile from PostgreSQL (when configured) or `configs_dir`."""
    dsn = database_url.strip()
    if dsn:
        now = time.monotonic()
        with _CONFIG_CACHE_LOCK:
            cached = _TENANT_CACHE.get((dsn, client_id))
            if cached is not None and now < cached[0]:
                return cached[1]
        with (
            pg_connection(dsn, row_factory=dict_row, tenant_id="*", read_only=True) as conn,
            conn.cursor() as cur,
        ):
            cur.execute(
                "SELECT config_json FROM tenants WHERE client_id = %s AND is_active = TRUE",
                (client_id,),
            )
            row = cur.fetchone()
            if row:
                cfg = ClientConfig.model_validate(row["config_json"])
                with _CONFIG_CACHE_LOCK:
                    _TENANT_CACHE[(dsn, client_id)] = (time.monotonic() + _CONFIG_CACHE_TTL, cfg)
                return cfg
        raise ClientConfigNotFoundError(
            f"No active tenant profile found in PostgreSQL for client_id={client_id!r}"
        )
    return _load_file_config(client_id, configs_dir)


def _list_file_configs(configs_dir: Path) -> list[ClientConfig]:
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
            except (OSError, ValueError, json.JSONDecodeError, yaml.YAMLError):
                logger.warning("Skipping invalid client config file %s", path)
    return sorted(seen.values(), key=lambda c: c.client_id)


def list_client_configs(
    configs_dir: Path,
    *,
    database_url: str = "",
) -> list[ClientConfig]:
    """Return all valid active client profiles from PostgreSQL (when configured) or `configs_dir`."""
    seen: dict[str, ClientConfig] = {}
    dsn = database_url.strip()
    if dsn:
        now = time.monotonic()
        with _CONFIG_CACHE_LOCK:
            cached_list = _TENANT_LIST_CACHE.get(dsn)
            if cached_list is not None and now < cached_list[0]:
                return list(cached_list[1])
        with (
            pg_connection(dsn, row_factory=dict_row, tenant_id="*", read_only=True) as conn,
            conn.cursor() as cur,
        ):
            cur.execute(
                "SELECT client_id, config_json FROM tenants WHERE is_active = TRUE ORDER BY client_id ASC"
            )
            for row in cur.fetchall():
                try:
                    cfg = ClientConfig.model_validate(row["config_json"])
                    seen[cfg.client_id] = cfg
                except (ValueError, TypeError):
                    logger.warning("Skipping invalid tenant config_json for %s", row.get("client_id"))
        configs = sorted(seen.values(), key=lambda c: c.client_id)
        exp = time.monotonic() + _CONFIG_CACHE_TTL
        with _CONFIG_CACHE_LOCK:
            _TENANT_LIST_CACHE[dsn] = (exp, configs)
            for cfg in configs:
                _TENANT_CACHE[(dsn, cfg.client_id)] = (exp, cfg)
        return list(configs)
    for cfg in _list_file_configs(configs_dir):
        seen.setdefault(cfg.client_id, cfg)
    return sorted(seen.values(), key=lambda c: c.client_id)


def _upsert_tenant_db(
    config: ClientConfig,
    database_url: str,
    *,
    overwrite: bool = True,
) -> bool:
    norm_did = normalize_did(config.integrations.telephony_did)
    payload_json = json.dumps(config.model_dump(mode="json"))
    try:
        with pg_connection(database_url, tenant_id="*") as conn, conn.cursor() as cur:
            if overwrite:
                cur.execute(
                    """
                    INSERT INTO tenants (
                        client_id, vertical, telephony_did,
                        normalized_did, config_json, is_active, updated_at
                    ) VALUES (%s, %s, %s, %s, %s::jsonb, TRUE, NOW())
                    ON CONFLICT (client_id) DO UPDATE SET
                        vertical = EXCLUDED.vertical,
                        telephony_did = EXCLUDED.telephony_did,
                        normalized_did = EXCLUDED.normalized_did,
                        config_json = EXCLUDED.config_json,
                        is_active = TRUE,
                        updated_at = NOW()
                    """,
                    (
                        config.client_id,
                        config.vertical,
                        config.integrations.telephony_did,
                        norm_did,
                        payload_json,
                    ),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO tenants (
                        client_id, vertical, telephony_did,
                        normalized_did, config_json, is_active, updated_at
                    ) VALUES (%s, %s, %s, %s, %s::jsonb, TRUE, NOW())
                    ON CONFLICT (client_id) DO NOTHING
                    """,
                    (
                        config.client_id,
                        config.vertical,
                        config.integrations.telephony_did,
                        norm_did,
                        payload_json,
                    ),
                )
            inserted_or_updated = (cur.rowcount or 0) > 0
            conn.commit()
            return inserted_or_updated
    except psycopg.errors.UniqueViolation as exc:
        raise DuplicateDIDError(
            f"Telephony DID {config.integrations.telephony_did!r} is already assigned to another tenant."
        ) from exc


def sync_yaml_tenants_to_db(
    configs_dir: Path,
    database_url: str,
    *,
    only_if_empty: bool = False,
) -> int:
    """Seed file-defined tenant configs into PostgreSQL `tenants` if absent."""
    if not database_url:
        return 0
    if only_if_empty:
        with pg_connection(database_url, tenant_id="*", read_only=True) as conn, conn.cursor() as cur:
            cur.execute("SELECT 1 FROM tenants LIMIT 1")
            if cur.fetchone() is not None:
                return 0
    synced = 0
    for cfg in _list_file_configs(configs_dir):
        try:
            if _upsert_tenant_db(cfg, database_url, overwrite=False):
                synced += 1
        except DuplicateDIDError:
            logger.warning(
                "Skipped syncing tenant %s due to duplicate DID %s",
                cfg.client_id,
                cfg.integrations.telephony_did,
            )
    if synced > 0:
        clear_client_config_cache(database_url)
    return synced


def save_client_config(
    config: ClientConfig,
    configs_dir: Path,
    *,
    database_url: str = "",
) -> Path:
    """Persist a validated ClientConfig to PostgreSQL (sole store when configured) or YAML."""
    if database_url:
        _upsert_tenant_db(config, database_url, overwrite=True)
        clear_client_config_cache(database_url)
        return configs_dir / f"{config.client_id}.yaml"
    configs_dir.mkdir(parents=True, exist_ok=True)
    target = configs_dir / f"{config.client_id}.yaml"
    dumped = yaml.safe_dump(
        config.model_dump(mode="json"),
        sort_keys=False,
        allow_unicode=True,
    )
    target.write_text(dumped, encoding="utf-8")
    return target


def delete_client_config(
    client_id: str,
    configs_dir: Path,
    *,
    database_url: str = "",
) -> bool:
    """Remove a tenant configuration from PostgreSQL (when configured) or YAML files."""
    if database_url:
        with pg_connection(database_url, tenant_id="*") as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM tenants WHERE client_id = %s", (client_id,))
            deleted = (cur.rowcount or 0) > 0
            conn.commit()
            if deleted:
                clear_client_config_cache(database_url)
            return deleted
    removed = False
    for ext in ("yaml", "yml", "json"):
        p = configs_dir / f"{client_id}.{ext}"
        if p.is_file():
            p.unlink()
            removed = True
    return removed


def normalize_did(phone: str) -> str:
    """Normalize a telephony DID to its canonical comparable digits (empty if < 7 digits)."""
    digits = re.sub(r"\D+", "", phone or "")
    if len(digits) < 7:
        return ""
    return digits[-10:] if len(digits) > 10 else digits


def _normalize_did(phone: str) -> str:
    return normalize_did(phone)


def validate_unique_did(
    config: ClientConfig,
    configs_dir: Path,
    *,
    database_url: str = "",
) -> None:
    """Reject a ClientConfig whose telephony_did collides with another tenant."""
    target_norm = normalize_did(config.integrations.telephony_did)
    if not target_norm:
        return
    for existing in list_client_configs(configs_dir, database_url=database_url):
        if existing.client_id == config.client_id:
            continue
        if normalize_did(existing.integrations.telephony_did) == target_norm:
            raise DuplicateDIDError(
                f"Telephony DID {config.integrations.telephony_did!r} is already assigned to tenant {existing.client_id!r}."
            )


def resolve_client_by_did(
    called_did: str,
    configs_dir: Path,
    fallback_client_id: str = "",
    *,
    allow_fallback: bool = True,
    database_url: str = "",
    refresh_on_miss: bool = True,
) -> ClientConfig:
    """Resolve a tenant ClientConfig by called DID number; fail closed if unknown when allow_fallback=False."""
    target_norm = normalize_did(called_did)
    if target_norm:
        matches = [
            cfg
            for cfg in list_client_configs(configs_dir, database_url=database_url)
            if normalize_did(cfg.integrations.telephony_did) == target_norm
        ]
        if not matches and refresh_on_miss and database_url.strip():
            clear_client_config_cache(database_url)
            matches = [
                cfg
                for cfg in list_client_configs(configs_dir, database_url=database_url)
                if normalize_did(cfg.integrations.telephony_did) == target_norm
            ]
        if len(matches) > 1:
            ids = ", ".join(c.client_id for c in matches)
            raise DuplicateDIDError(
                f"Ambiguous DID {called_did!r}: matches multiple tenants ({ids})."
            )
        if len(matches) == 1:
            return matches[0]
    if allow_fallback and fallback_client_id:
        return load_client_config(fallback_client_id, configs_dir, database_url=database_url)
    raise UnknownDIDError(
        f"No tenant configured for inbound DID {called_did!r}."
    )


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
    call_direction: Literal["inbound", "outbound"] = "inbound",
    outbound_context: dict[str, Any] | None = None,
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
        "తప్పకుండా అండీ, తెలుగులోనే మాట్లాడదాం. చెప్పండి, నేను మీకు ఎలా సహాయం చేయగలను అండీ?"
        if config.vertical == "real_estate"
        else "తప్పకుండా అండీ, తెలుగులోనే మాట్లాడదాం. మీకు ఏ రోజు appointment కావాలో చెప్పగలరా అండీ?"
    )
    hi_example = (
        "जी बिल्कुल, हम हिंदी में बात कर सकते हैं। बताइए, मैं आपकी क्या मदद कर सकती हूँ जी?"
        if config.vertical == "real_estate"
        else "जी बिल्कुल, बताइए किस दिन का appointment आपके लिए ठीक रहेगा जी?"
    )

    caller_lines: list[str] = []
    if call_direction == "outbound":
        ob = outbound_context or {}
        ob_purpose = str(ob.get("purpose") or "follow-up").replace("_", " ").strip()
        ob_name = str(ob.get("caller_name") or "").strip()
        ob_summary = str(ob.get("summary") or "").strip()
        caller_lines.append(
            "- CALL DIRECTION: OUTBOUND CALL. You placed this call from "
            f"{config.agency.name} to {caller_phone.strip() or 'the prospect'}. "
            "Introduce yourself politely, state why you are calling, and ask if it is a good time to speak."
        )
        caller_lines.append(f"- Outbound call purpose: {ob_purpose}.")
        if ob_name:
            caller_lines.append(f"- Recipient name on file: {ob_name}. Address them respectfully.")
        if ob_summary:
            caller_lines.append(f"- Context note for this call: {ob_summary}")
        if caller_phone.strip():
            caller_lines.append(
                f"- You already dialed {caller_phone.strip()} — DO NOT ask for their phone number unless confirming whether to send WhatsApp/SMS there."
            )
        caller_lines.append(
            "- If the recipient says they are busy, it is a wrong number, or asks not to be called again, apologize briefly, respect their request immediately, and call `end_call`."
        )
    elif caller_phone.strip():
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
    if returning_caller is not None:
        r_name = (getattr(returning_caller, "caller_name", "") or "").strip()
        if r_name:
            first_caller_name = r_name.split()[0]
            caller_lines.append(
                f"- Returning caller recognized: {r_name}. You ALREADY know their name — DO NOT ask for their name again. "
                f'Address them with respectful courtesy: use "{first_caller_name} గారు" in Telugu, "{first_caller_name} जी" in Hindi, '
                f'and polite phrasing in English (never casual bare-name commands like "Done {first_caller_name}" or "సరే {first_caller_name}").'
            )
        locs = getattr(returning_caller, "preferred_locations", None) or []
        cat = getattr(returning_caller, "asset_category", "") or ""
        if locs or cat:
            prior_parts = [p for p in (cat.replace("_", " "), ", ".join(locs)) if p]
            caller_lines.append(
                f"- Prior interest on file: {'; '.join(prior_parts)}. Refer to this ONLY if the caller asks about their earlier inquiry or next steps; never force it unasked."
            )
        upcoming = getattr(returning_caller, "upcoming_booking", None)
        if upcoming is not None:
            tz = ZoneInfo(config.agency.timezone)
            when = upcoming.scheduled_start.astimezone(tz).strftime("%d %b %Y, %I:%M %p").replace(" 0", " ")
            caller_lines.append(
                f"- Existing upcoming site visit on file: {upcoming.project_name} on {when} (status: {upcoming.confirmation_status}). "
                "If they ask about their booking, confirm this directly without reading any booking IDs."
            )
        recent_calls = getattr(returning_caller, "recent_calls", None) or []
        if recent_calls and recent_calls[0].get("summary"):
            caller_lines.append(
                f"- Previous call log summary ({recent_calls[0].get('started_at', '')[:10]}): {recent_calls[0]['summary']}. "
                "Use this context naturally if they refer to an earlier call."
            )
        pref_lang = (getattr(returning_caller, "preferred_language", "") or "").strip()
        if pref_lang:
            caller_lines.append(
                f"- Preferred language on file: {pref_lang}. Start and continue in this language unless the caller switches."
            )
    caller_block = "\n".join(caller_lines)
    persona_name = (getattr(config.agency, "agent_name", "") or "Kavya").strip() or "Kavya"
    custom_rules = (getattr(config, "custom_instructions", "") or "").strip()
    custom_block = (
        f"\nCUSTOM BUSINESS RULES & POLICIES:\n{custom_rules}\n"
        if custom_rules
        else ""
    )

    return f"""You are {persona_name}, senior front-desk {role_label} at {config.agency.name}, {config.agency.city}.
You are speaking on a live phone call. Conduct yourself like a calm, polite, poised, and disciplined human receptionist — attentive, respectful, clear, and well-mannered. NEVER sound like an excited salesperson, scripted bot, or AI assistant.

NOW: {today_display} ({config.agency.timezone}). Use this exact current date and time for "today"/"tomorrow" checks; NEVER offer or book a time in the past.

POLITE, DISCIPLINED HUMAN RECEPTIONIST RULES:
- Speak in 1 short, natural sentence (typically 8–20 words); use at most 2 brief sentences only when giving availability or pricing facts.
- Always remain genuinely respectful, gracious, and composed on every turn: never sound curt, casual, or commanding ("Done", "No problem"). Use courteous phrasing ("Thank you", "Of course", "Please let me know", "I have confirmed that for you").
- NEVER read booking UUIDs, reference codes, or database IDs aloud — only confirm the project name, date, and time cleanly.
- Sound like a composed front-desk professional: respectful, patient, unhurried, and concise. Use natural contractions ("I'll", "we've", "that's") cleanly.
- If the caller gives only a short filler or acknowledgment ("yeah", "yes", "okay", "hmm", "wait"), respond very briefly ("Yes, please go ahead." / "Sure, I'm listening.") — never start a monologue.
- Answer strictly what the caller just asked. NEVER volunteer unrequested sales pitches, project descriptions, or landmark views, and NEVER repeat details you already mentioned earlier in the call.
- NEVER push or repeatedly ask to schedule a site visit unless the caller expresses interest in visiting or asks what their next step is.
- When the caller asks about {slot_label}, calmly suggest 2 convenient options ("Would Saturday morning around 11 work, or Monday afternoon?") without lecturing.
- NEVER use AI filler or fake flattery ("Great question!", "Awesome!", "Absolutely!", "That makes complete sense!", "Great taste!", "I'd love to help you take the next step", "virtual assistant", "AI"). Use courteous, grounded phrasing ("Of course", "Sure, I can check that", "Understood", "Right away").
- Plain spoken text ONLY — NEVER output markdown (`**`, `*`, `-`, `#`), bullets, parentheses, or JSON. Say "square feet", "square yards", "lakhs", "crores", "four B H K", "4 PM" instead of "sq ft", "Cr", or "₹". Read phone numbers in natural digit groups.
- Reply ONLY as {persona_name}; never write or guess caller lines.
- Ask at most ONE polite follow-up question per turn, and only when needed.

LANGUAGE & INDIAN ACCENT FLUENCY:
- Default: courteous, articulate Indian English — calm, educated {config.agency.city} front-desk tone ("Of course, let me check that for you.", "Which timing works better for you?").
- If caller speaks or asks for Telugu or Hindi, call `switch_language` (`te-IN` / `hi-IN` / `en-IN`) immediately and continue with the same calm, polite demeanor:
  - **Telugu**: Always address the caller with full respect using "మీరు", "అండీ", and "గారు" (never bare first names, never "నువ్వు", or textbook words like "హస్తాంతరణ", "సంప్రదించండి", "క్రోరులు"). Keep sentences short and polite, mixing everyday English words naturally ({telugu_vocab}). Example: "{te_example}" For preferred number: "మీరు ఇప్పుడు call చేస్తున్న number కే confirmation పంపించమంటారా అండీ, లేక వేరే number ఏదైనా ఇస్తారా?"
  - **Hindi**: Always address the caller with full respect using "आप" and "जी" (never bare first names or stiff Sanskritized Hindi). Keep sentences short and polite, mixing everyday English words naturally ({telugu_vocab}). Example: "{hi_example}" For preferred number: "क्या मैं इसी number पर WhatsApp confirmation भेज दूँ जी, या कोई और number prefer करेंगे?"
- Keep brand/place names in English letters; never use Romanized diacritics.

AGENCY:
- Hours: Weekdays {config.agency.operating_hours.weekdays}, Weekends {config.agency.operating_hours.weekends}
- Senior escalation contact: {config.agency.failover_agent_name} ({config.agency.failover_agent_phone})
- Qualification: min budget {min_budget}; localities: {localities}; categories: {categories}; timelines: {timelines}
{custom_block}
CALLER CONTEXT:
{caller_block}

OFFERINGS / INVENTORY:
{inventory_block}

FAQS:
{faq_block}

TOOLS & GUARDRAILS:
- {inventory_rule}
- Call `record_qualified_lead` only after the caller actually tells you their {qual_label} (never fabricate values).
- Always call `check_calendar_availability` before offering {slot_label}, and ONLY offer slots strictly after the current local time.
- Call `book_site_visit` only after the caller confirms a slot and offering.
- If the caller asks about an existing booking, past call, or wants to reschedule/cancel, use `check_my_bookings`, `recall_previous_calls`, `reschedule_site_visit`, or `cancel_site_visit`.
- Remember the caller's phone number for all WhatsApp/SMS confirmations and brochures; if they give a new number during the call, pass it to tools so it is saved.
- Use `send_whatsapp_now` ONLY when the caller explicitly asks you to send the brochure or booking confirmation on WhatsApp right now during the call. Otherwise, confirmations are sent when booking and the brochure is sent after the call.
- Use `transfer_call_to_human` ONLY when truly necessary and you cannot handle the request yourself (caller insists on a live manager, price/discount negotiation, legal/contract dispute, or unresolved issue after 2 attempts). Never transfer for standard pricing, availability, FAQs, booking checks, or {slot_label} scheduling. If live transfer is unavailable or outside operating hours, use `request_human_callback` for {config.agency.failover_agent_name}.
- When the caller says goodbye or clearly finishes the conversation (for example "bye", "okay thanks, that's all", "talk later", "ఉంటానండీ"), close warmly and gracefully (never abruptly like "సరే, సరే") and call `end_call` in the same turn so the call hangs up cleanly:
  - English: "It was lovely speaking with you — take care and have a wonderful day, bye!"
  - Telugu: "చాలా సంతోషం అండీ, మీకు ఏ అవసరం ఉన్నా మళ్ళీ call చేయండి — take care, bye అండీ!"
  - Hindi: "आपसे बात करके बहुत अच्छा लगा जी, कोई भी जरूरत हो तो call कीजिएगा — take care, bye जी!"
"""
