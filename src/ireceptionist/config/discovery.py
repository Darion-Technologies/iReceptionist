"""Per-call discovery policy. No booking or messaging authority lives here."""

import re
from typing import Literal

from pydantic import BaseModel

LANGUAGES = {"en-IN": "English", "te-IN": "Telugu", "hi-IN": "Hindi"}
GOODBYE = ("మాట్లాడినందుకు ధన్యవాదాలండీ. మళ్లీ కలుద్దాం!", "बात करने के लिए धन्यवाद जी। फिर मिलेंगे!")


def local(language, english, telugu, hindi):
    return {"te-IN": telugu, "hi-IN": hindi}.get(language, english)


def choose_language(text: str, locked: str = "") -> str:
    """Only explicit requests override an established language."""
    line = text.lower().strip(" .?!।,")
    if line in {"hello", "hi", "hello sir", "hey", "hello madam"}:
        return locked
    for code, names in (
        ("te-IN", "telugu|తెలుగు|तेलुगु"),
        ("hi-IN", "hindi|हिंदी|हिन्दी|హిందీ"),
        ("en-IN", "english|इंग्लिश|अंग्रेज़ी|अंग्रेजी|ఆంగ్లం|ఇంగ్లీష్|ఇంగ్లిష్"),
    ):
        if re.search(
            rf"^(?:please )?(?:{names})(?: only| please|లో| में)?$|"
            rf"(?:speak|talk|switch|continue|prefer|reply|respond) (?:to |in )?(?:{names})\b|"
            rf"(?:{names})(?:లో| లో| mein| lo| में).*(?:మాట్లాడ|చెప్ప|बात|बोल|बताइ|bolo|matlad)",
            line,
        ):
            return code
    if locked:
        return locked
    if line in {"సరే", "అవును", "లేదు", "हाँ", "जी", "ठीक है", "नहीं", "okay", "yes", "no"}:
        return ""
    if (
        re.search("తెలుగులో|కావాలి|నాకు|చెప్పండి|నమస్కారం", line)
        or len(re.findall(r"[ఀ-౿]+", line)) >= 2
    ):
        return "te-IN"
    if re.search("नमस्ते|मुझे|चाहिए|बताइए", line) or len(re.findall(r"[ऀ-ॿ]+", line)) >= 2:
        return "hi-IN"
    if re.search(r"\b(naaku|naku|kavali|kaavali|cheppandi|matladandi)\b", line):
        return "te-IN"
    if re.search(r"\b(mujhe|chahiye|bataiye|kijiye)\b", line):
        return "hi-IN"
    if re.search(
        r"\b(i|we|please|can|could|want|need|what|how|looking|is|are|do|would|my|where|when|tell|hello)\b",
        line,
    ):
        return "en-IN"
    return ""


class Detail(BaseModel):
    field: str
    status: Literal["confirmed", "partial", "declined", "inapplicable", "missing"]
    value: str


CORE = ("name", "phone")
SALES = (
    "property",
    "location",
    "budget",
    "purpose",
    "timeline",
    "configuration",
    "financing",
    "decision_maker",
    "requirements",
    "project",
    "visit",
    "purchase_intent",
    "concerns",
)
FOLLOWUP = ("callback", "consent", "next_action")
WEIGHTS = {
    "budget": 25,
    "timeline": 20,
    "property": 15,
    "location": 15,
    "visit": 15,
    "purchase_intent": 10,
}


def checklist(config):
    fields = (
        SALES
        if config.vertical == "real_estate"
        else ("service", "preferred_time", "requirements")
    )
    return tuple(
        dict.fromkeys(
            (*CORE, *fields, *config.qualification.extra_questions, *FOLLOWUP)
        )
    )


def discovery_prompt(config):
    sales = ""
    if config.vertical == "real_estate":
        sales = """Act like an experienced consultative property adviser. Establish a useful fit before requesting contact information. Understand the move, priorities,
constraints and timing. Match at most two verified listings to stated needs and explain one trade-off.
For objections acknowledge the specific concern, clarify the constraint, then offer a verified alternative.
If nothing fits, say so. Never invent availability, discounts, returns or urgency. Offer a visit or callback
once when useful and welcome. For visit and purchase_intent use yes or no only for explicit answers.
Record maximum budget in INR digits, location by name, and property and timeline using matching agency category and timeline codes only when accurate. Keep tentative answers partial."""
    return f"""
DISCOVERY
Answer the immediate question first. For genuine enquiries, naturally discover relevant details,
one question at a time. Prioritize {", ".join(config.qualification.priorities) or "the caller’s goal and constraints"}.
{sales}
Remember all volunteered details together. Use previous answers to narrow your next question.
Fields: {", ".join(checklist(config))}. Use only caller evidence. Include updates and corrections,
replace outdated values, mark uncertain facts partial, withdrawn facts missing, refusals declined.
Never infer consent or treat an offered action as completed.
Do not repeat known or declined questions. Confirm critical details before taking action.
Skip irrelevant or sensitive questions. Respect time pressure, refusals and goodbyes immediately.
Before a natural close recap the agreed next action and resolve any essential gaps if welcome.
Never speak internal notes, scores, field names or tool names.
"""


def snapshot(config, facts, language):
    fields = checklist(config)
    missing = [
        k
        for k in fields
        if k not in facts or facts[k]["status"] in ("partial", "missing")
    ]
    result = {"language": language, "details": dict(facts), "missing": missing}
    if config.vertical != "real_estate":
        return result
    # Readiness is separate from CRM qualification. Unknown signals never count as refusals.
    if any(facts.get(k, {}).get("status") != "confirmed" for k in WEIGHTS):
        return result
    values = {k: facts[k]["value"].lower() for k in WEIGHTS}
    if any(values[k] not in ("yes", "no") for k in ("visit", "purchase_intent")):
        return result
    rules = config.qualification
    matches = {
        "visit": values["visit"] == "yes",
        "purchase_intent": values["purchase_intent"] == "yes",
    }
    for key, options in (
        ("location", rules.target_localities),
        ("property", rules.supported_asset_categories),
        ("timeline", rules.supported_timelines),
    ):
        matches[key] = not options or any(
            opt.lower().replace("_", " ") == values[key].replace("_", " ")
            for opt in options
        )
    budget = values["budget"].replace(",", "")
    if (
        not budget.isascii()
        or not budget.isdigit()
        or len(budget) > 12
        or int(budget) <= 0
    ):
        return result
    matches["budget"] = int(budget) >= rules.min_budget_inr
    score = sum(weight for key, weight in WEIGHTS.items() if matches[key])
    result.update(
        score=score,
        band="Hot"
        if score >= 80
        else "Warm"
        if score >= 60
        else "Nurture"
        if score >= 40
        else "Low",
    )
    return result


def matches_script(text: str, code: str) -> bool:
    """Script check only. A transcription can still contain borrowed words."""
    allowed = {"en-IN": r"[a-zA-Z]", "te-IN": r"[ఀ-౿]", "hi-IN": r"[ऀ-ॿ]"}.get(code)
    return not allowed or not any(
        c.isalpha() and not re.fullmatch(allowed, c) for c in text
    )


# Native-script loanwords pass the script check. Replace standalone sales terms only.
_SALES_WORDS = {
    "te-IN": {
        "బడ్జెట్": "ఖర్చు పరిమితి",
        "ప్లాట్": "స్థలం",
        "సైట్ విజిట్": "స్థల సందర్శన",
        "లొకేషన్": "ప్రాంతం",
        "ప్రైస్": "ధర",
        "టైమ్": "సమయం",
        "థాంక్యూ": "ధన్యవాదాలు",
    },
    "hi-IN": {
        "बजट": "खर्च की सीमा",
        "खुला प्लॉट": "खाली भूखंड",
        "प्लॉट": "भूखंड",
        "प्लाट": "भूखंड",
        "साइट विजिट": "स्थल का दौरा",
        "लोकेशन": "इलाका",
        "प्राइस": "कीमत",
        "टाइम": "समय",
        "थैंक यू": "धन्यवाद",
    },
}


def native_terms(text: str, code: str) -> str:
    for term, replacement in _SALES_WORDS.get(code, {}).items():
        text = re.sub(r"(?<![\wఀ-౿ऀ-ॿ])" + term + r"(?![\wఀ-౿ऀ-ॿ])", replacement, text)
    return text
