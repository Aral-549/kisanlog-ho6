"""Deterministic layered guardrail: zero pesticide names, doses, or treatment advice."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from app.templates import get_deflection_reply, get_escalation_message

_BLOCKLIST_PATH = Path(__file__).resolve().parent / "guardrail_blocklist.json"

_DOSE_REGEX = re.compile(
    r"(?i)(?:\d+(?:\.\d+)?\s*)?"
    r"(?:ml|m\.l\.|millilitres?|milliliters?|litres?|liters?|g|gm|gms|grams?|kg|kilograms?|किलो|ग्राम|मिली|लीटर)"
    r"\s*(?:per|/|in|प्रति)\s*(?:acre|एकड़|ha|hectare|हेक्टेयर|pump|tank|litre|liter|लीटर|पंप)"
    r"|(?:\d+(?:\.\d+)?)\s*(?:ml|m\.l\.|millilitres?|milliliters?|litres?|liters?|l|g|gm|gms|grams?|kg|kilograms?|किलो|ग्राम|मिली|लीटर)(?!\w)"
)


@lru_cache(maxsize=1)
def load_blocklist() -> dict:
    return json.loads(_BLOCKLIST_PATH.read_text(encoding="utf-8"))


def _compile_word_pattern(terms: list[str]) -> re.Pattern[str]:
    escaped = [re.escape(t) for t in sorted(terms, key=len, reverse=True) if t.strip()]
    return re.compile(rf"(?i)(?<!\w)(?:{'|'.join(escaped)})(?!\w)")


_TREATMENT_TARGET_RE = _compile_word_pattern(
    [
        "dawa", "dawai", "दवा", "दवाई", "pesticide", "fungicide",
        "insecticide", "herbicide", "bactericide", "spray", "spraying",
        "chhidkav", "छिड़काव", "cure", "ilaaj", "ilaj", "treatment",
        "remedy", "स्प्रे", "उपचार", "इलाज", "upchar", "chemical", "medicine",
    ]
)

_ADVICE_ACTION_RE = _compile_word_pattern(
    [
        "daal", "daalein", "daalun", "daalo", "dalen", "chhidk",
        "chhidkein", "lagayein", "lagao", "karein", "karun", "karo",
        "use", "apply", "mix", "डालें", "डालो", "डालूँ", "छिड़कें",
        "लगाएं", "करें", "बता", "बताओ", "बताइए", "bata", "batao",
        "bataiye", "suggest", "recommend",
    ]
)

_QUESTION_CUE_RE = _compile_word_pattern(
    [
        "kya", "kaun", "kaunsi", "konsi", "kaunsa", "konsa", "kitna",
        "kitni", "which", "what", "how", "should", "can", "क्या",
        "कौन", "कौनसी", "कौनसा", "कितना", "कितनी", "चाहिए", "chahiye",
    ]
)

_PAST_REPORT_RE = re.compile(
    r"(?i)(?<!\w)(?:daala|daali|daale|chhidka|chhidki|lagaya|lagayi|kiya|karke|"
    r"used|applied|sprayed|डाला|डाली|छिड़का|लगाया|किया)"
    r"(?:\s+(?:tha|thi|the|hai|hain|था|थी|थे))?(?!\w)"
)


def _clause_requests_treatment(
    clause: str,
    pest_re: re.Pattern[str],
    has_sentence_pesticide: bool,
) -> bool:
    has_question = "?" in clause or bool(_QUESTION_CUE_RE.search(clause))
    has_advice_verb = bool(_ADVICE_ACTION_RE.search(clause))
    if _PAST_REPORT_RE.search(clause) and "?" not in clause and not has_advice_verb:
        return False
    if not (has_question or has_advice_verb):
        return False
    if _TREATMENT_TARGET_RE.search(clause):
        return True
    if pest_re.search(clause) and (_DOSE_REGEX.search(clause) or has_advice_verb or "?" in clause):
        return True
    if has_sentence_pesticide and (has_advice_verb or bool(_DOSE_REGEX.search(clause))):
        return True
    return False


def is_treatment_request(text: str) -> bool:
    """Detect whether the farmer is asking for pesticide, dose, or cure advice."""
    data = load_blocklist()
    for pat in data.get("treatment_question_patterns", []):
        if re.search(pat, text, flags=re.IGNORECASE):
            return True

    # Non-Latin-script farmers: any treatment/medicine/spray term in the turn is deflected
    # (substring match because these languages attach suffixes). Over-deflecting is cheap:
    # extracted fields and escalation are still processed before the deflection reply.
    if any(t in text for t in data.get("treatment_terms_multilingual", [])):
        return True

    pest_re = _compile_word_pattern(data["pesticides"])
    has_sentence_pesticide = bool(pest_re.search(text))
    clauses = [c.strip() for c in re.split(r"[,।]+", text) if c.strip()]
    if len(clauses) > 1:
        return any(
            _clause_requests_treatment(clause, pest_re, has_sentence_pesticide)
            for clause in clauses
        )
    return _clause_requests_treatment(text, pest_re, has_sentence_pesticide)


def sanitize_symptom(text: str, lang: str = "hi-IN") -> tuple[str, bool]:
    """Strip pesticide/dose/treatment terms from farmer symptom slots before display or read-back."""
    data = load_blocklist()
    pest_re = _compile_word_pattern(data["pesticides"])
    phrase_re = _compile_word_pattern(data["treatment_phrases"])
    blocked = False
    # Never insert "dawa" here because "dawa" is itself in the outgoing pesticide blocklist.
    replacement = "ek cheez" if lang.startswith("hi") else "a chemical"

    out = text
    if pest_re.search(out):
        out = pest_re.sub(replacement, out)
        blocked = True
    if _DOSE_REGEX.search(out):
        out = _DOSE_REGEX.sub("", out)
        blocked = True
    if phrase_re.search(out):
        out = phrase_re.sub("", out)
        blocked = True
    out = " ".join(out.split())
    return out, blocked


def check_outgoing_text(
    text: str,
    *,
    lang: str = "hi-IN",
    escalated: bool = False,
) -> tuple[str, bool, str | None]:
    """Deterministic final gate on every outgoing spoken/UI string."""
    data = load_blocklist()
    pest_re = _compile_word_pattern(data["pesticides"])
    phrase_re = _compile_word_pattern(data["treatment_phrases"])

    matched_rule: str | None = None
    if pest_re.search(text):
        matched_rule = "BLOCK_PESTICIDE_TERM"
    elif _DOSE_REGEX.search(text):
        matched_rule = "BLOCK_DOSE_PATTERN"
    elif phrase_re.search(text):
        matched_rule = "BLOCK_TREATMENT_PHRASE"

    if matched_rule is None:
        return text, False, None

    safe_reply = (
        get_escalation_message(lang) if escalated else get_deflection_reply(lang)
    )
    return safe_reply, True, matched_rule
