"""Deterministic Indian agricultural transcript normalizer (spec section 9.2)."""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from app.schemas import AreaUnit, AreaValue, DateValue, DurationUnit, DurationValue, GrowthStage

_LEXICON_PATH = Path(__file__).resolve().parent / "lexicon.json"

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

_NUMBER_WORDS: dict[str, float] = {
    "ek": 1, "एक": 1, "one": 1,
    "do": 2, "दो": 2, "two": 2,
    "teen": 3, "tin": 3, "तीन": 3, "three": 3,
    "char": 4, "chaar": 4, "चार": 4, "four": 4,
    "paanch": 5, "panch": 5, "पांच": 5, "पाँच": 5, "five": 5,
    "chhe": 6, "chhah": 6, "che": 6, "छह": 6, "छे": 6, "six": 6,
    "saat": 7, "sat": 7, "सात": 7, "seven": 7,
    "aath": 8, "ath": 8, "आठ": 8, "eight": 8,
    "nau": 9, "नौ": 9, "nine": 9,
    "das": 10, "दस": 10, "ten": 10,
    "gyarah": 11, "ग्यारह": 11, "eleven": 11,
    "barah": 12, "बारह": 12, "twelve": 12,
    "terah": 13, "तेरह": 13, "thirteen": 13,
    "chaudah": 14, "चौदह": 14, "fourteen": 14,
    "pandrah": 15, "pandra": 15, "पंद्रह": 15, "पन्द्रह": 15, "fifteen": 15,
    "solah": 16, "सोलह": 16, "sixteen": 16,
    "satrah": 17, "सत्रह": 17, "seventeen": 17,
    "atharah": 18, "अठारह": 18, "eighteen": 18,
    "unnis": 19, "उन्नीस": 19, "nineteen": 19,
    "bees": 20, "बीस": 20, "twenty": 20,
    "pachis": 25, "pachchis": 25, "पच्चीस": 25, "twenty five": 25,
    "tees": 30, "तीस": 30, "thirty": 30,
    "chalis": 40, "चालीस": 40, "forty": 40,
    "pachas": 50, "पचास": 50, "fifty": 50,
    "aadha": 0.5, "aadhe": 0.5, "adha": 0.5, "आधा": 0.5, "आधे": 0.5, "half": 0.5,
    "sava": 1.25, "सवा": 1.25,
    "dedh": 1.5, "डेढ़": 1.5,
    "dhai": 2.5, "ढाई": 2.5,
}

_NUMBER_WORDS.update({
    # Bengali
    "এক": 1, "দুই": 2, "তিন": 3, "চার": 4, "পাঁচ": 5, "ছয়": 6, "সাত": 7, "আট": 8, "নয়": 9, "দশ": 10, "আড়াই": 2.5, "দেড়": 1.5,
    # Marathi (Hindi forms already above)
    "दोन": 2, "पाच": 5, "सहा": 6, "नऊ": 9, "दहा": 10, "अडीच": 2.5, "दीड": 1.5,
    # Tamil
    "ஒன்று": 1, "ஒரு": 1, "இரண்டு": 2, "மூன்று": 3, "நான்கு": 4, "ஐந்து": 5, "ஆறு": 6, "ஏழு": 7, "எட்டு": 8, "ஒன்பது": 9, "பத்து": 10,
    # Telugu
    "ఒకటి": 1, "ఒక": 1, "అయిదు": 5, "రెండు": 2, "మూడు": 3, "నాలుగు": 4, "ఐదు": 5, "ఆరు": 6, "ఏడు": 7, "ఎనిమిది": 8, "తొమ్మిది": 9, "పది": 10,
    # Kannada
    "ಒಂದು": 1, "ಎರಡು": 2, "ಮೂರು": 3, "ನಾಲ್ಕು": 4, "ಐದು": 5, "ಆರು": 6, "ಏಳು": 7, "ಎಂಟು": 8, "ಒಂಬತ್ತು": 9, "ಹತ್ತು": 10,
    # Gujarati
    "એક": 1, "બે": 2, "ત્રણ": 3, "ચાર": 4, "પાંચ": 5, "છ": 6, "સાત": 7, "આઠ": 8, "નવ": 9, "દસ": 10, "અઢી": 2.5, "દોઢ": 1.5,
    # Malayalam
    "ഒന്ന്": 1, "ഒരു": 1, "രണ്ട്": 2, "മൂന്ന്": 3, "നാല്": 4, "അഞ്ച്": 5, "ആറ്": 6, "ഏഴ്": 7, "എട്ട്": 8, "ഒൻപത്": 9, "പത്ത്": 10,
    # Punjabi
    "ਇੱਕ": 1, "ਦੋ": 2, "ਤਿੰਨ": 3, "ਚਾਰ": 4, "ਪੰਜ": 5, "ਛੇ": 6, "ਸੱਤ": 7, "ਅੱਠ": 8, "ਨੌਂ": 9, "ਦਸ": 10, "ਢਾਈ": 2.5, "ਡੇਢ": 1.5,
    # Odia
    "ଏକ": 1, "ଦୁଇ": 2, "ତିନି": 3, "ଚାରି": 4, "ପାଞ୍ଚ": 5, "ଛଅ": 6, "ସାତ": 7, "ଆଠ": 8, "ନଅ": 9, "ଦଶ": 10,
})

_MONTHS: dict[str, int] = {
    "january": 1, "jan": 1, "जनवरी": 1,
    "february": 2, "feb": 2, "फरवरी": 2,
    "march": 3, "mar": 3, "मार्च": 3,
    "april": 4, "apr": 4, "अप्रैल": 4,
    "may": 5, "मई": 5,
    "june": 6, "jun": 6, "जून": 6,
    "july": 7, "jul": 7, "जुलाई": 7,
    "august": 8, "aug": 8, "अगस्त": 8,
    "september": 9, "sep": 9, "sept": 9, "सितंबर": 9, "सितम्बर": 9,
    "october": 10, "oct": 10, "अक्टूबर": 10, "अक्तूबर": 10,
    "november": 11, "nov": 11, "नवंबर": 11, "नवम्बर": 11,
    "december": 12, "dec": 12, "दिसंबर": 12, "दिसम्बर": 12,
}


@lru_cache(maxsize=1)
def load_lexicon() -> dict:
    return json.loads(_LEXICON_PATH.read_text(encoding="utf-8"))


def get_agri_keyterms() -> list[str]:
    return list(load_lexicon().get("keyterms", []))[:200]


_HALF_SCOPE_FOLLOWERS = frozenset({"khet", "खेत", "fasal", "फसल", "plot", "field", "the"})
_EK_CORNER_FOLLOWERS = frozenset({"kone", "कोने", "corner"})


def normalize_digits_and_numbers(text: str) -> str:
    """Normalize Devanagari digits and common Hindi/Hinglish number words."""
    # every Indic-script digit (Bengali, Gurmukhi, Gujarati, Odia, Tamil, Telugu, Kannada, Malayalam, Devanagari) -> ASCII
    out = "".join(
        str(unicodedata.decimal(c)) if (not c.isascii() and c.isdecimal()) else c for c in text
    )
    out = re.sub(r"(?i)\btwenty[\s-]+five\b", "25", out)

    # Handle "sade <word/digit>" => X + 0.5
    def _replace_sade(match: re.Match[str]) -> str:
        nxt = match.group(1).lower()
        base = _NUMBER_WORDS.get(nxt)
        if base is None:
            try:
                base = float(nxt)
            except ValueError:
                return match.group(0)
        val = base + 0.5
        return str(int(val) if val.is_integer() else val)

    out = re.sub(
        r"(?i)\b(?:sade|saadhe|साढ़े)\s+([^\s,।.]+)",
        _replace_sade,
        out,
    )

    tokens = re.split(r"(\s+|[,।.?!]+)", out)
    replaced: list[str] = []
    for idx, tok in enumerate(tokens):
        low = tok.lower()
        if low in _NUMBER_WORDS:
            next_words = [
                nxt_tok.lower()
                for nxt_tok in tokens[idx + 1 :]
                if nxt_tok and not nxt_tok.isspace() and not re.fullmatch(r"[,।.?!]+", nxt_tok)
            ]
            next_word = next_words[0] if next_words else ""
            next_two = tuple(next_words[:2])
            if low in {"aadha", "aadhe", "adha", "आधा", "आधे", "half"} and (
                next_word in _HALF_SCOPE_FOLLOWERS
                or (low == "half" and next_two == ("of", "the"))
            ):
                replaced.append(tok)
                continue
            if low in {"ek", "एक", "one"} and next_word in _EK_CORNER_FOLLOWERS:
                replaced.append(tok)
                continue
            val = _NUMBER_WORDS[low]
            replaced.append(str(int(val) if float(val).is_integer() else val))
        else:
            replaced.append(tok)
    return "".join(replaced)


def normalize_transcript(text: str) -> str:
    """Clean whitespace and convert Devanagari digits / Hindi number words to canonical numbers."""
    collapsed = " ".join(text.strip().split())
    return normalize_digits_and_numbers(collapsed)


def extract_crop(norm_text: str) -> tuple[str | None, str | None]:
    crops: dict[str, str] = load_lexicon()["crops"]
    low = norm_text.lower()
    for term in sorted(crops.keys(), key=len, reverse=True):
        if re.search(rf"(?<!\w){re.escape(term.lower())}(?!\w)", low):
            return crops[term], term
    return None, None


def extract_growth_stage(norm_text: str) -> tuple[GrowthStage | None, str | None]:
    stages: dict[str, str] = load_lexicon()["growth_stages"]
    low = norm_text.lower()
    for term in sorted(stages.keys(), key=len, reverse=True):
        if re.search(rf"(?<!\w){re.escape(term.lower())}(?!\w)", low):
            return stages[term], term  # type: ignore[return-value]
    return None, None


def _is_negated_scope_phrase(low: str, phrase: str) -> bool:
    start = low.find(phrase)
    if start == -1:
        return False
    after = low[start + len(phrase) : start + len(phrase) + 25]
    if re.match(r"\s*(?:mein|me|में)?\s*(?:nahi|nahin|नहीं|not|no)\b", after):
        return True
    before = low[max(0, start - 20) : start]
    if re.search(r"(?:not|no)\s+(?:the\s+)?$", before):
        return True
    return False



def _unit_regex(units: dict[str, str]) -> str:
    """Alternation of unit words; ASCII units need a word boundary, Indic units allow inflected suffixes."""
    parts = []
    for u in sorted(units.keys(), key=len, reverse=True):
        parts.append(re.escape(u) + ("" if not u.isascii() else r"(?!\w)"))
    return "|".join(parts)


def extract_area(norm_text: str) -> tuple[AreaValue | None, str | None]:
    units: dict[str, str] = load_lexicon()["area_units"]
    low = norm_text.lower()

    scope_words: list[str] = []
    share: float | None = None
    for phrase, sc in (
        ("poore khet", 1.0),
        ("poora khet", 1.0),
        ("saara khet", 1.0),
        ("puri fasal", 1.0),
        ("whole plot", 1.0),
        ("whole field", 1.0),
        ("entire field", 1.0),
        ("पूरा खेत", 1.0),
        ("पूरे खेत", 1.0),
        ("सारा खेत", 1.0),
        ("पूरी फसल", 1.0),
        ("aadha khet", 0.5),
        ("aadhe khet", 0.5),
        ("0.5 khet", 0.5),
        ("half of the field", 0.5),
        ("half the field", 0.5),
        ("half field", 0.5),
        ("half plot", 0.5),
        ("0.5 the field", 0.5),
        ("आधा खेत", 0.5),
        ("आधे खेत", 0.5),
        ("0.5 खेत", 0.5),
    ):
        if phrase in low and not _is_negated_scope_phrase(low, phrase):
            scope_words.append(phrase)
            share = sc if share is None else max(share, sc)

    unit_pat = _unit_regex(units)
    m = re.search(rf"(\d+(?:\.\d+)?)\s*({unit_pat})", low)
    if m:
        amt = float(m.group(1))
        raw_unit = m.group(2)
        canon_unit: AreaUnit = units[raw_unit]  # type: ignore[assignment]
        effective_share = share
        if canon_unit == "percent" and effective_share is None and 0.0 <= amt <= 100.0:
            effective_share = min(1.0, amt / 100.0)
        return (
            AreaValue(
                amount=amt,
                unit=canon_unit,
                share_of_plot=effective_share,
                scope_words=scope_words,
            ),
            m.group(0),
        )

    if scope_words:
        return (
            AreaValue(
                amount=None,
                unit="fraction",
                share_of_plot=share,
                scope_words=scope_words,
            ),
            scope_words[0],
        )

    for local_phrase in ("ek kone", "one corner", "a corner", "एक कोने"):
        if local_phrase in low:
            return (
                AreaValue(
                    amount=None,
                    unit="fraction",
                    share_of_plot=None,
                    scope_words=[local_phrase],
                ),
                local_phrase,
            )

    return None, None


def extract_duration(norm_text: str) -> tuple[DurationValue | None, str | None]:
    units: dict[str, str] = load_lexicon()["duration_units"]
    low = norm_text.lower()
    unit_pat = _unit_regex(units)
    has_sowing_verb = bool(
        re.search(r"(?:boya|bowai|buwai|planted|sowed|sowing|बुवाई|बोया)", low)
    )
    matches = list(re.finditer(rf"(\d+(?:\.\d+)?)\s*({unit_pat})", low))
    for m in matches:
        after = low[m.end() :]
        is_sowing_offset = bool(
            re.match(r"\s*(?:pehle|pahle|ago|पहले)\b(?!\s*(?:se|since|से))", after)
        )
        if is_sowing_offset and (has_sowing_verb or len(matches) > 1):
            continue
        amt = float(m.group(1))
        raw_unit = m.group(2)
        canon_unit: DurationUnit = units[raw_unit]  # type: ignore[assignment]
        approx = any(w in low for w in ("lagbhag", "karib", "around", "about", "लगभग", "करीब"))
        return DurationValue(amount=amt, unit=canon_unit, approx=approx), m.group(0)

    if any(p in low for p in ("pichhle hafte", "last week", "पिछले हफ्ते")):
        return DurationValue(amount=1, unit="week", approx=True), "pichhle hafte"
    if any(p in low for p in ("kal se", "since yesterday", "कल से")):
        return DurationValue(amount=1, unit="day", approx=True), "kal se"
    if any(p in low for p in ("aaj subah", "today morning", "आज सुबह")):
        return DurationValue(amount=1, unit="day", approx=True), "aaj subah"

    return None, None


# Approximate (month, day) of the most recent festival occurrence; used only as a coarse sowing anchor
# and always stored with precision="relative". Lunar-calendar festivals move every year (2026 values).
_FESTIVALS: dict[str, tuple[int, int]] = {
    "diwali": (11, 8), "divali": (11, 8), "deepawali": (11, 8), "दीवाली": (11, 8), "deepavali": (11, 8), "दिवाली": (11, 8), "दीपावली": (11, 8), "दिवाळी": (11, 8),
    "दीपावळी": (11, 8), "તીવાળી": (11, 8), "દિવાળી": (11, 8), "தீபாவளி": (11, 8), "దీపావళి": (11, 8),
    "ದೀಪಾವಳಿ": (11, 8), "ദീപാവലി": (11, 8), "ਦੀਵਾਲੀ": (11, 8), "দীপাবলি": (11, 8), "ଦୀପାବଳି": (11, 8),
    "dussehra": (10, 20), "dasara": (10, 20), "दशहरा": (10, 20), "ਦੁਸਹਿਰਾ": (10, 20),
    "holi": (3, 4), "होली": (3, 4), "ਹੋਲੀ": (3, 4),
    "sankranti": (1, 14), "संक्रांति": (1, 14), "సంక్రాంతి": (1, 14), "pongal": (1, 14), "पोंगल": (1, 14), "பொங்கல்": (1, 14),
    "onam": (8, 26), "ओणम": (8, 26), "ഓണം": (8, 26),
    "rakhi": (8, 28), "raksha bandhan": (8, 28), "राखी": (8, 28),
    "ganesh chaturthi": (9, 14), "गणेश चतुर्थी": (9, 14),
    "baisakhi": (4, 14), "वैशाखी": (4, 14), "ਵਿਸਾਖੀ": (4, 14),
    "ugadi": (3, 19), "उगादी": (3, 19), "ఉగాది": (3, 19), "ಯುಗಾದಿ": (3, 19), "gudi padwa": (3, 19), "गुढीपाडवा": (3, 19),
}
_SOW_ROOTS = (
    "boya", "boyi", "boi ", "bowai", "buwai", "bua ", "sow", "plant", "ropai", "बुवाई", "बोया", "बोई", "रोपाई", "पेरणी",
    "বপন", "রোপণ", "বুনে", "விதை", "நட்ட", "நடவு", "విత్త", "నాటు", "నాటిన", "ಬಿತ್ತ", "ನಾಟಿ",
    "વાવ", "વાવણી", "വിത", "നട്ട", "നടീൽ", "ਬੀਜ", "ਬਿਜਾਈ", "ବୁଣ", "ରୋପଣ", "पेर",
)


def _festival_sowing_date(low: str, ref: date) -> tuple[DateValue | None, str | None]:
    if not any(r in low for r in _SOW_ROOTS):
        return None, None
    for name in sorted(_FESTIVALS, key=len, reverse=True):
        hit = re.search(rf"(?<!\w){re.escape(name)}" if name.isascii() else re.escape(name), low)
        if not hit:
            continue
        month, day = _FESTIVALS[name]
        year = ref.year if (month, day) <= (ref.month, ref.day) else ref.year - 1
        return DateValue(iso=date(year, month, day).isoformat(), precision="relative"), hit.group(0)
    return None, None


def _last_period_sowing_date(low: str, ref: date) -> tuple[DateValue | None, str | None]:
    if not any(r in low for r in _SOW_ROOTS):
        return None, None
    m = re.search(r"(?<!\w)(?:pichhle|pichle|pichhla|last|पिछले|पिछला)\s+(mahine|mahina|month|hafte|hafta|week|महीने|महीना|हफ्ते|हफ्ता)", low)
    if not m:
        return None, None
    days = 30 if m.group(1).startswith(("mah", "mon", "मह")) else 7
    return DateValue(iso=(ref - timedelta(days=days)).isoformat(), precision="relative"), m.group(0)


def extract_sowing_date(norm_text: str, today: date | None = None) -> tuple[DateValue | None, str | None]:
    ref = today or date(2026, 12, 12)
    low = norm_text.lower()
    month_pat = "|".join(re.escape(m) for m in sorted(_MONTHS.keys(), key=len, reverse=True))

    m1 = re.search(rf"(\d{{1,2}})(?:st|nd|rd|th)?\s+({month_pat})(?!\w)", low)
    m1_rev = (
        None
        if m1
        else re.search(rf"(?<!\w)({month_pat})\s+(\d{{1,2}})(?:st|nd|rd|th)?(?!\w)", low)
    )
    if m1 or m1_rev:
        if m1:
            day_num = int(m1.group(1))
            month_num = _MONTHS[m1.group(2)]
            raw_date = m1.group(0)
        else:
            assert m1_rev is not None
            month_num = _MONTHS[m1_rev.group(1)]
            day_num = int(m1_rev.group(2))
            raw_date = m1_rev.group(0)
        if 1 <= day_num <= 31:
            year = ref.year if month_num <= ref.month else ref.year - 1
            try:
                iso = date(year, month_num, day_num).isoformat()
                return DateValue(iso=iso, precision="day"), raw_date
            except ValueError:
                return None, None

    unit_ago = r"(\d+(?:\.\d+)?)\s*(mahine|mahina|hafte|hafta|din|months?|weeks?|days?|महीने|महीना|हफ्ते|हफ्ता|दिन)\s*(?:pehle|pahle|ago|पहले)"
    sow_verb = r"(?:boya|bowai|buwai|planted|sowed|sowing|बुवाई|बोया)"
    m2 = re.search(rf"{sow_verb}[^।,.]{{0,25}}?{unit_ago}", low)
    m2_rev = re.search(rf"{unit_ago}[^।,.]{{0,25}}?{sow_verb}", low) if not m2 else None
    rel_match = m2 or m2_rev
    if rel_match:
        amt = float(rel_match.group(1))
        unit_str = rel_match.group(2)
        days = (
            int(amt * 30)
            if unit_str.startswith(("mah", "mon", "मह"))
            else (int(amt * 7) if unit_str.startswith(("haf", "wee", "हफ")) else int(amt))
        )
        iso = (ref - timedelta(days=days)).isoformat()
        return DateValue(iso=iso, precision="relative"), rel_match.group(0)

    m3 = re.search(rf"(?<!\w)({month_pat})\s*(?:mein|me|in|में)?\s*(?:boya|planted|sowed|बोया)", low)
    if m3:
        month_num = _MONTHS[m3.group(1)]
        year = ref.year if month_num <= ref.month else ref.year - 1
        return DateValue(iso=f"{year:04d}-{month_num:02d}-01", precision="month"), m3.group(1)

    fest, fest_raw = _festival_sowing_date(low, ref)
    if fest:
        return fest, fest_raw
    return _last_period_sowing_date(low, ref)
