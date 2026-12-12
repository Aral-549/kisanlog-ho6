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


def is_treatment_request(text: str) -> bool:
    """Detect whether the farmer is asking for pesticide, dose, or cure advice."""
    data = load_blocklist()
    for pat in data.get("treatment_question_patterns", []):
        if re.search(pat, text, flags=re.IGNORECASE):
            return True
    low = text.lower()
    if any(w in low for w in ("dawa", "dawai", "दवा", "दवाई", "pesticide", "fungicide", "insecticide", "spray", "cure", "ilaaj", "ilaj", "treatment", "उपचार", "इलाज")):
        if any(q in low for q in ("?", "kya", "kaun", "konsi", "kitna", "which", "what", "how", "bata", "बता", "क्या", "कौन", "कितना", "suggest", "recommend", "daal", "daalein")):
            return True
    pest_re = _compile_word_pattern(data["pesticides"])
    if pest_re.search(text) and (
        _DOSE_REGEX.search(text)
        or any(q in low for q in ("?", "kya", "kaun", "kitna", "which", "what", "should", "daal", "daalein", "spray", "chhidk"))
    ):
        return True
    return False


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
