"""Corrections that arrive WITHOUT a usable new value.

Corrections that carry a value ("area is wrong, it is 2 acres") are already handled by the
extractor. This module covers the rest, so the farmer is never silently ignored:

  named   "sowing date galat hai"   -> field known, value missing: ask for that field only
  vague   "area thoda kam hai"      -> field known, no figure: ask for the exact figure
  which   "galat hai, do hai"       -> a bare number, field unknown: ask area or duration

Field-name words are covered for Hindi/Hinglish/English. Other languages still get the
"which" path (correction word + bare number), because that needs no field word.
All word lists are AI-written and need native-speaker review.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from app.schemas import FieldName

Kind = Literal["named", "vague", "which"]

# "wrong / not right / change" in the 11 supported languages.
_CORRECTION_WORDS = (
    "galat", "ghalat", "wrong", "incorrect", "not right", "sahi nahi", "theek nahi", "change",
    "badlo", "badal", "गलत", "सही नहीं", "ठीक नहीं", "बदल", "ভুল", "चुकीचे", "चुकीचा", "தவறு",
    "తప్పు", "ತಪ್ಪು", "ખોટું", "ખોટો", "തെറ്റ്", "ਗਲਤ", "ਗ਼ਲਤ", "ଭୁଲ",
)
_CORRECTION_RE = re.compile("|".join(re.escape(w) for w in _CORRECTION_WORDS), re.I)

_VAGUE_WORDS = (
    "thoda kam", "thoda zyada", "thoda jyada", "thora kam", "kam hai", "zyada hai", "jyada hai",
    "kuch kam", "kuch zyada", "a bit less", "a bit more", "a little less", "a little more",
    "bit less", "bit more", "less than", "more than that", "smaller", "bigger", "थोड़ा कम",
    "थोड़ा ज्यादा", "थोड़ा ज़्यादा", "कम है", "ज्यादा है", "ज़्यादा है", "कुछ कम", "कुछ ज्यादा",
)
_VAGUE_RE = re.compile("|".join(re.escape(w) for w in _VAGUE_WORDS), re.I)

# Field-name words. Order matters: more specific fields are tested first.
_FIELD_WORDS: list[tuple[FieldName, tuple[str, ...]]] = [
    ("sowing_date", ("sowing", "buwai", "buai", "bowai", "boya", "बुवाई", "बुआई", "बोया", "बोई", "बोवाई")),
    ("since_when", ("since when", "kab se", "kitne din", "how long", "duration", "since", "कब से",
                    "कितने दिन", "कितने दिनों")),
    ("area_affected", ("area", "rakba", "rakbaa", "hissa", "kitna khet", "एरिया", "रकबा", "हिस्सा",
                       "क्षेत्र", "कितना खेत")),
    ("growth_stage", ("growth stage", "stage", "avastha", "अवस्था")),
    ("crop", ("crop", "fasal", "फसल", "फ़सल")),
    ("symptom", ("symptom", "lakshan", "bimari", "लक्षण", "बीमारी")),
]

_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
_UNIT_AFTER_NUMBER_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:acre|acres|bigha|bighas|hectare|hectares|ha|katha|guntha|din|days?|weeks?|"
    r"hafte|mahine|months?|एकड़|बीघा|हेक्टेयर|दिन|हफ्ते|महीने)(?![a-z])",
    re.I,
)


@dataclass(frozen=True)
class Clarification:
    kind: Kind
    field: FieldName | None = None
    number: str | None = None  # bare number kept for the follow-up ("which" path)


def _clean(text: str) -> str:
    return " ".join(re.sub(r"[।.?!,]+", " ", text.lower()).split())


def detect_field(norm_text: str) -> FieldName | None:
    low = _clean(norm_text)
    for field, words in _FIELD_WORDS:
        if any(w in low for w in words):
            return field
    return None


def detect_clarification(norm_text: str) -> Clarification | None:
    """Call only when the turn changed no field. Returns what to ask, or None."""
    low = _clean(norm_text)
    is_correction = bool(_CORRECTION_RE.search(low))
    is_vague = bool(_VAGUE_RE.search(low))
    if not (is_correction or is_vague):
        return None
    field = detect_field(low)
    numbers = _NUMBER_RE.findall(low)
    if field is not None:
        return Clarification("vague" if is_vague and not numbers else "named", field)
    # No field word. A bare number (no unit) after a correction word is ambiguous.
    if numbers and not _UNIT_AFTER_NUMBER_RE.search(low):
        return Clarification("which", None, numbers[0])
    if is_vague:
        return Clarification("which")
    return None


def apply_pending_number(norm_text: str, number: str, area_unit: str | None, duration_unit: str | None) -> str | None:
    """Turn an answer to the 'which' question into a transcript the extractor understands.

    Returns None when the field is unclear or no safe unit is known (caller then asks normally).
    """
    field = detect_field(norm_text)
    if _NUMBER_RE.search(norm_text) or field not in {"area_affected", "since_when"}:
        return None
    if field == "area_affected" and area_unit in {"acre", "bigha", "hectare", "katha", "guntha"}:
        return f"{number} {area_unit}"
    if field == "since_when" and duration_unit in {"day", "week", "month"}:
        return f"{number} {duration_unit}s"
    return None
