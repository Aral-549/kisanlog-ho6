"""LLM + regex structured extractor, CorrectionPatch parser, and field merge logic."""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from datetime import UTC, date, datetime
from typing import Any

from app.guardrail import is_treatment_request, sanitize_symptom
from app.llm import LlmGateway
from app.normalize import (
    extract_area,
    extract_crop,
    extract_duration,
    extract_growth_stage,
    extract_sowing_date,
    normalize_transcript,
)
from app.schemas import (
    AreaValue,
    CorrectionChange,
    CorrectionPatch,
    DateValue,
    DurationValue,
    FieldName,
    FieldReport,
    FieldValue,
    HistoryEntry,
)
from app.templates import (
    get_deflection_reply,
    get_deny_all_reply,
    get_didnt_hear_reply,
    get_escalation_message,
    get_greeting,
    get_missing_field_question,
    get_non_escalated_close,
)

logger = logging.getLogger(__name__)

_CONFIRM_WORDS = frozenset(
    {
        "haan", "ha", "haanji", "hanji", "sahi hai", "sahi", "theek hai", "thik hai",
        "yes", "yeah", "ok", "okay", "correct", "confirm", "confirmed", "bilkul",
        "हाँ", "हां", "हाँ जी", "सही है", "सही", "ठीक है", "जी",
    }
)

_REPEAT_WORDS = frozenset(
    {"repeat", "dobara", "phir se", "fir se", "dubara", "दोबारा", "फिर से", "सुनाओ"}
)

_DENY_WORDS = frozenset({"nahi", "nahin", "no", "galat", "wrong", "नहीं", "गलत"})

_CROP_GLOSSARY = (
    "Indian crop/unit glossary: dhan/dhaan/chawal/paddy=rice; gehun/gehu=wheat; "
    "makka/makai=maize; kapas=cotton; ganna=sugarcane; sarson=mustard; "
    "chana=chickpea; arhar/tur=pigeon_pea; aloo=potato; tamatar=tomato; "
    "do/teen/paanch acre=2/3/5 acre; teen hafte=3 week; das din=10 day."
)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def format_field_display(field: FieldName, value: Any, raw: str | None = None) -> str:
    if value is None:
        return ""
    if field == "area_affected":
        if isinstance(value, dict):
            value = AreaValue.model_validate(value)
        if isinstance(value, AreaValue):
            if value.amount is not None:
                amt = int(value.amount) if float(value.amount).is_integer() else value.amount
                return f"{amt} {value.unit}" if value.unit != "unknown" else str(amt)
            if value.scope_words:
                return value.scope_words[0]
            if value.share_of_plot is not None:
                return f"{int(value.share_of_plot * 100)}% plot"
    elif field == "since_when":
        if isinstance(value, dict):
            value = DurationValue.model_validate(value)
        if isinstance(value, DurationValue) and value.amount is not None:
            amt = int(value.amount) if float(value.amount).is_integer() else value.amount
            return f"{amt} {value.unit}" if value.unit != "unknown" else str(amt)
    elif field == "sowing_date":
        if isinstance(value, dict):
            value = DateValue.model_validate(value)
        if isinstance(value, DateValue) and value.iso:
            return raw.strip() if raw else value.iso
    # A parsed object with no amount (e.g. "pichhle somvar se") shows the farmer's words,
    # never the Python repr "amount=None unit='unknown'".
    if raw and not isinstance(value, (str, int, float)):
        return raw.strip()
    return str(value)


def make_field_value(
    field: FieldName,
    value: Any,
    raw: str | None,
    turn_id: str,
    confidence: float = 0.85,
    lang: str = "hi-IN",
) -> FieldValue:
    if field == "symptom" and isinstance(value, str):
        value, _ = sanitize_symptom(value, lang=lang)
        if raw:
            raw, _ = sanitize_symptom(raw, lang=lang)
    elif field == "area_affected" and isinstance(value, dict):
        value = AreaValue.model_validate(value)
    elif field == "since_when" and isinstance(value, dict):
        value = DurationValue.model_validate(value)
    elif field == "sowing_date" and isinstance(value, dict):
        value = DateValue.model_validate(value)

    disp = format_field_display(field, value, raw)
    return FieldValue(
        value=value,
        raw=raw or disp,
        display=disp,
        confidence=confidence,
        sourceTurnId=turn_id,
        missing=False,
    )


_DEVA = "\u0900-\u097f"


def _cue(pattern: str) -> re.Pattern[str]:
    """Latin cues start on a word boundary ("hole" must not match "whole");
    Devanagari cues must not sit inside a longer Devanagari word on the left."""
    if re.match(r"[a-z]", pattern):
        return re.compile(rf"\b{pattern}", flags=re.I)
    return re.compile(rf"(?<![{_DEVA}]){pattern}")


_SPECIFIC_SYMPTOM_CUES = tuple(
    _cue(p)
    for p in (
        "peel", "पील", "yellow", "murjha", "मुरझा", "wilt", "sookh", "सूख", r"dry\b", "drying",
        "keed", "कीड़", "worm", "sundi", "सुंडी", "tiddi", "टिड्डी", "locust",
        "jhulsa", "झुलस", "blast", "blight", "dhabb", "धब्ब", "spot", "chhed", "छेद",
        r"holes?\b", "burn", "fudka", "फुदका", "tela", "तेला", "mahu", "aphid", "safed makkhi",
        "whitefly", "tungro", "dead heart", "white ear", r"gal(?:\b|na|ne|ta|te|ti|a\b|i\b)",
        r"गल(?!त)", r"rot(?!at)", "stunt",
        # Odia (AI-written, needs native review): yellow, dry/wilt, insect, locust, burnt, spot
        "ହଳଦ", "ଶୁଖ", "ପୋକ", "ପଙ୍ଗପାଳ", "ଜଳି", "ଦାଗ",
    )
)
_GENERIC_SYMPTOM_CUES = tuple(
    _cue(p) for p in ("problem", "samasya", "समस्या", "kharab", "खराब", "nuksan", "नुकसान")
)
# Question words and "tell me" requests, matched as whole words anywhere in the clause.
_ASK_ANY = re.compile(
    r"(?:^|\s)(?:kya|kaun\w*|kitn\w*|kaise|kab|kahan|what|which|how|when|where|describe|tell"
    r"|bataen|bataiye|bataye|batayen|batao|batana"
    r"|क्या|कौन\S*|कितन\S*|कैसे|कब|कहाँ|कहां|बताएँ|बताएं|बताइए|बताइये|बताओ|बताना)(?=\s|$)",
    flags=re.I,
)
# A verb that says damage happened turns "kya karun / kitna / bataiye" into a complaint.
_DAMAGE_VERB = re.compile(
    r"(?:^|\s)(?:ho\s+(?:gaya|gayi|gai|gaye|raha|rahi|rahe|chuka|chuki|chuke)|hua|hui|hue|jaata|jaati|jaate"
    r"|aa\s+(?:gaya|gayi|gai|gaye|raha|rahi|rahe)|lag\s+(?:raha|rahi|rahe|gaya|gayi|gaye)|pad\s+(?:gaya|gayi|gaye|gai)"
    r"|हो\s+(?:गया|गई|गयी|गए|रहा|रही|रहे|चुका|चुकी|चुके)|हुआ|हुई|हुए|जाता|जाती|जाते"
    r"|आ\s+(?:गया|गई|गयी|गए)|लग\s+(?:रहा|रही|रहे|गया|गई|गए)|पड\s+(?:गया|गई|गयी|गए))(?=\s|$)",
    flags=re.I,
)
# "What should I do / kya karun" asks for help about a problem the farmer is reporting.
_HELP_SEEK = re.compile(
    # normalize_transcript reads English "do" as the Hindi number word, so "do" may arrive as "2".
    r"(?:^|\s)(?:kya\s+kar\w*|kaise\s+theek\w*|what\s+(?:should|can)\s+i\s+(?:do|2)|what\s+to\s+(?:do|2)|how\s+to\s+fix"
    r"|क्या\s+कर\S*|कैसे\s+ठीक\S*)(?=\s|$)",
    flags=re.I,
)


def _is_question_clause(clause: str) -> bool:
    c = _norm_for_match(clause)
    if _HELP_SEEK.search(c) and not c.startswith(("kya ", "क्या ", "what ", "how ")):
        return False
    asks = "?" in clause or bool(_ASK_ANY.search(c))
    return asks and not _DAMAGE_VERB.search(c)


def _extract_symptom_heuristic(norm_text: str, lang: str) -> tuple[str | None, str | None]:
    clauses = re.split(r"(?:[,।]+|(?<!\d)\.(?!\d))", norm_text)
    hits: list[str] = []
    for clause in clauses:
        low = clause.lower().strip()
        specific = any(p.search(low) for p in _SPECIFIC_SYMPTOM_CUES)
        generic = any(p.search(low) for p in _GENERIC_SYMPTOM_CUES)
        # "Samasya / problem" alone names no symptom when the clause is a question or a request
        # ("kitne hisse mein samasya hai?", "apni samasya bataen"). Statements keep it.
        if generic and not specific and _is_question_clause(low):
            continue
        if specific or generic:
            sanitized, _ = sanitize_symptom(clause.strip(), lang=lang)
            if sanitized:
                hits.append(sanitized)
    if hits:
        joined = ", ".join(hits[:2])
        return joined, joined
    return None, None


def regex_extract_fields(
    norm_text: str,
    *,
    lang: str = "hi-IN",
    last_asked_field: FieldName | None = None,
) -> dict[FieldName, tuple[Any, str]]:
    """Deterministic regex extraction fallback for all 6 report fields."""
    out: dict[FieldName, tuple[Any, str]] = {}

    crop_val, crop_raw = extract_crop(norm_text)
    if crop_val and crop_raw:
        out["crop"] = (crop_val, crop_raw)

    stage_val, stage_raw = extract_growth_stage(norm_text)
    if stage_val and stage_raw:
        out["growth_stage"] = (stage_val, stage_raw)

    area_val, area_raw = extract_area(norm_text)
    if area_val and area_raw:
        out["area_affected"] = (area_val, area_raw)

    dur_val, dur_raw = extract_duration(norm_text)
    if dur_val and dur_raw:
        out["since_when"] = (dur_val, dur_raw)

    date_val, date_raw = extract_sowing_date(norm_text)
    if date_val and date_raw:
        out["sowing_date"] = (date_val, date_raw)

    sym_val, sym_raw = _extract_symptom_heuristic(norm_text, lang)
    if sym_val and sym_raw:
        out["symptom"] = (sym_val, sym_raw)

    # Bare number fallback (e.g. "5" when asked about area_affected or duration)
    if not out and last_asked_field:
        m_num = re.fullmatch(
            r"\s*(?:(?:nahi|nahin|नहीं)\s*,?\s*)?(\d+(?:\.\d+)?)\s*",
            norm_text,
            flags=re.I,
        )
        if m_num:
            num = float(m_num.group(1))
            if last_asked_field == "area_affected":
                out["area_affected"] = (AreaValue(amount=num, unit="acre"), m_num.group(1))
            elif last_asked_field == "since_when":
                out["since_when"] = (DurationValue(amount=num, unit="day"), m_num.group(1))

    return out


_CONFIRM_ONLY_TOKENS = frozenset(
    {
        "haan", "ha", "haanji", "hanji", "sahi", "hai", "theek", "thik",
        "yes", "yeah", "ok", "okay", "correct", "confirm", "confirmed", "bilkul", "ji",
        "हाँ", "हां", "सही", "ठीक", "जी", "है", "बिलकुल",
    }
)


def detect_simple_intent(norm_text: str) -> str | None:
    low = " ".join(re.sub(r"[।.?!,]+", " ", norm_text.lower()).split())
    if is_treatment_request(norm_text):
        return "ask_treatment"
    words = low.split()
    has_neg = any(w in {"nahi", "nahin", "not", "no", "galat", "नहीं", "गलत"} for w in words)
    if low in _CONFIRM_WORDS or (
        not has_neg
        and words
        and len(words) <= 4
        and all(w in _CONFIRM_ONLY_TOKENS for w in words)
        and not regex_extract_fields(norm_text)
    ):
        return "confirm"
    if low in _REPEAT_WORDS:
        return "repeat"
    if low in _DENY_WORDS:
        return "deny_all"
    return None


def _coerce_llm_value(field: FieldName, raw_val: Any, raw_str: str | None, norm_text: str) -> Any:
    if raw_val is None:
        return None
    if field == "area_affected":
        if isinstance(raw_val, dict):
            return AreaValue.model_validate(raw_val)
        parsed, _ = extract_area(f"{raw_val} {raw_str or ''}".strip() or norm_text)
        if parsed:
            return parsed
        if isinstance(raw_val, (int, float)):
            return AreaValue(amount=float(raw_val), unit="acre")
        return AreaValue(amount=None, unit="unknown", scope_words=[str(raw_val)])
    if field == "since_when":
        if isinstance(raw_val, dict):
            return DurationValue.model_validate(raw_val)
        parsed, _ = extract_duration(str(raw_val))
        if parsed:
            return parsed
        if isinstance(raw_val, (int, float)):
            return DurationValue(amount=float(raw_val), unit="day")
        return DurationValue(amount=None, unit="unknown")
    if field == "sowing_date":
        if isinstance(raw_val, dict):
            return DateValue.model_validate(raw_val)
        raw_text = str(raw_val).strip()
        parsed, _ = extract_sowing_date(raw_text)
        if parsed:
            return parsed
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_text):
            try:
                date.fromisoformat(raw_text)
            except ValueError:
                return None
            return DateValue(iso=raw_text, precision="day")
        if re.search(
            r"\b\d{1,2}(?:st|nd|rd|th)?\s+[a-z\u0900-\u097f]+\b|\b[a-z\u0900-\u097f]+\s+\d{1,2}(?:st|nd|rd|th)?\b",
            raw_text,
            flags=re.I,
        ):
            return None
        return DateValue(iso=raw_text, precision="relative")
    if field == "growth_stage":
        parsed, _ = extract_growth_stage(str(raw_val))
        return parsed or "unknown"
    if field == "crop":
        parsed, _ = extract_crop(str(raw_val))
        return parsed or str(raw_val).lower()
    return str(raw_val)


# Punctuation only; Devanagari vowel signs are not \w, so \W-based stripping would split words.
_MATCH_PUNCT = re.compile(r"[\"'\u201c\u201d\u2018\u2019.,!?\u0964\u0965;:()\[\]{}\u2026\-\u2013\u2014/]")


_ZERO_WIDTH = re.compile("[\u200b\u200c\u200d\ufeff]")

# Words that say nothing on their own; evidence made only of these grounds nothing.
_STOP_WORDS = frozenset(
    {
        "fasal", "फसल", "crop", "hai", "है", "hain", "हैं", "ho", "हो", "raha", "rahe", "rahi",
        "रहा", "रहे", "रही", "mera", "meri", "mere", "मेरा", "मेरी", "मेरे", "ka", "ki", "ke",
        "का", "की", "के", "ko", "को", "mein", "me", "में", "se", "से", "aur", "और", "ya", "या",
        "yeh", "ye", "यह", "ये", "woh", "वह", "kya", "क्या", "hal", "हाल", "the", "a", "an",
        "of", "in", "is", "are", "my", "and", "or", "it", "this", "tha", "thi", "था", "थी",
        "gaya", "gayi", "gai", "gaye", "गया", "गई", "गयी", "गए", "hua", "hui", "हुआ", "हुई",
        "aap", "aapki", "aapka", "आप", "आपकी", "आपका", "bataiye", "batao", "बताइए", "बताओ",
        "kaun", "kaunsi", "कौन", "kitne", "कितने", "si", "सी", "kab", "कब",
    }
)

_ORDINAL = re.compile(r"(\d+)(?:st|nd|rd|th)\b")


def _stem(tok: str) -> str:
    """Light English plural fold so "acres" matches "acre"."""
    return tok[:-1] if len(tok) > 3 and tok.endswith("s") and tok.isascii() else tok


def _norm_for_match(text: str) -> str:
    """Casefold, unify Devanagari spellings (nukta, chandrabindu, zero-width), drop punctuation."""
    s = unicodedata.normalize("NFD", text.casefold())
    s = _ZERO_WIDTH.sub("", s)
    s = s.replace("\u093c", "")  # nukta: फ़ == फ, ड़ == ड
    s = unicodedata.normalize("NFC", s).replace("\u0901", "\u0902")  # ँ -> ं
    s = _ORDINAL.sub(r"\1", s)  # 15th -> 15
    return " ".join(_stem(tok) for tok in _MATCH_PUNCT.sub(" ", s).split())


def _number_tokens(text: str) -> list[str]:
    return [tok for tok in _norm_for_match(text).split() if any(ch.isdigit() for ch in tok)]


def is_grounded(raw_evidence: str, *texts: str, value_text: str = "") -> bool:
    """True when the LLM's quoted evidence actually occurs in what the farmer said.

    Rules: every number in the evidence (and in the model's value) must appear as a whole
    word; the evidence must hold at least one content (non-stop) word; then either the
    whole phrase occurs on word boundaries, or at least 60% of its content words occur.
    """
    raw = _norm_for_match(raw_evidence or "")
    if not raw:
        return False
    hay = " ".join(_norm_for_match(t) for t in texts if t)
    if not hay:
        return False
    hay_tokens = set(hay.split())
    raw_tokens = raw.split()

    numbers = [tok for tok in raw_tokens if any(ch.isdigit() for ch in tok)]
    numbers += _number_tokens(value_text)
    if any(num not in hay_tokens for num in numbers):
        return False

    content = [tok for tok in raw_tokens if tok not in _STOP_WORDS and not any(ch.isdigit() for ch in tok)]
    if not content:
        return False
    if f" {raw} " in f" {hay} ":
        return True
    hits = sum(1 for tok in content if tok in hay_tokens)
    return hits / len(content) >= 0.6


_NOT_CROP_WORDS = frozenset(
    {
        "khet", "खेत", "field", "fields", "plot", "zameen", "jameen", "ज़मीन", "जमीन", "crop", "fasal",
        "फसल", "paudha", "paudhe", "पौधा", "पौधे", "plant", "plants", "patta", "patte", "patti", "पत्ता",
        "पत्ते", "पत्ती", "leaf", "leaves", "jad", "जड़", "root", "tana", "तना", "dana", "daane", "दाने",
        "acre", "एकड़", "bigha", "बीघा", "hissa", "हिस्सा", "kona", "कोना",
    }
)


def _looks_like_crop_name(raw: str) -> bool:
    """A 1-2 word quote with no field, plant-part, unit, symptom or number word."""
    words = [w for w in _norm_for_match(raw).split() if w not in _STOP_WORDS]
    if not words or len(words) > 2:
        return False
    norm_not_crop = {_norm_for_match(w) for w in _NOT_CROP_WORDS}
    for w in words:
        if w in norm_not_crop or any(ch.isdigit() for ch in w):
            return False
        if any(p.search(w) for p in _SPECIFIC_SYMPTOM_CUES) or any(p.search(w) for p in _GENERIC_SYMPTOM_CUES):
            return False
    return True


_UNIT_AND_ASK_WORDS = frozenset(
    {
        "acre", "एकड़", "bigha", "बीघा", "hectare", "हेक्टेयर", "kanal", "guntha", "din", "दिन", "दिनों",
        "day", "hafte", "hafta", "haftey", "हफ्ते", "हफ्ता", "हफ्तों", "week", "mahina", "mahine", "महीना",
        "महीने", "month", "saal", "साल", "year", "kitne", "kitna", "kitni", "कितने", "कितना", "कितनी",
        "how", "many", "much", "se", "से", "mein", "में", "since",
    }
)


def _quote_carries_amount(raw: str) -> bool:
    """True when the quote has a word other than units, ask words and stop words."""
    units = {_norm_for_match(w) for w in _UNIT_AND_ASK_WORDS}
    words = _norm_for_match(raw).split()
    return any(
        w not in units and w not in _STOP_WORDS and not any(ch.isdigit() for ch in w) for w in words
    )


def _value_numbers_text(val: Any) -> str:
    """The numbers the model put in `value`, as plain text ("2", "0.5"), for the grounding check."""
    if isinstance(val, dict):
        nums = [val.get(k) for k in ("amount", "share_of_plot") if isinstance(val.get(k), (int, float))]
    elif isinstance(val, (int, float)):
        nums = [val]
    else:
        return str(val or "")
    return " ".join(str(int(n)) if float(n).is_integer() else str(n) for n in nums)


# Sentence ends: ! ? danda, and a period that is not a decimal point ("2.5 acre" stays whole).
_SENTENCE_END = re.compile(r"(?<=[!?\u0964\u0965])\s*|(?<=(?<!\d)\.)(?!\d)\s*")
_PART_SPLIT = re.compile(r",|\s[\u2014\u2013-]\s|\u2014")
_ECHO_MIN_PART_WORDS = 4
_ECHO_COVER = 0.9


def _bot_prompt_texts() -> list[str]:
    texts: list[str] = []
    for lang in ("hi-IN", "en-IN"):
        texts += [
            get_greeting(lang), get_escalation_message(lang), get_non_escalated_close(lang),
            # Earlier escalation wording: cached reply audio can still be picked up by the mic.
            "आपकी बताई समस्या प्रकोप के चेतावनी संकेत से मिलती है। कृपया अभी अपने स्थानीय कृषि अधिकारी से संपर्क करें। आपकी रिपोर्ट चिह्नित कर दी गई है।",
            "What you described matches an outbreak warning sign. Please contact your local agriculture officer now. Your report has been flagged.",
            get_deflection_reply(lang), get_didnt_hear_reply(lang), get_deny_all_reply(lang),
        ]
        texts += [
            get_missing_field_question(f, lang)  # type: ignore[arg-type]
            for f in ("symptom", "crop", "area_affected", "since_when", "growth_stage", "sowing_date")
        ]
    return texts


_BOT_SETS: tuple[list[set[str]], list[set[str]]] | None = None


def _bot_sets() -> tuple[list[set[str]], list[set[str]]]:
    """(whole prompt sentences, prompt parts of 4+ words) as word sets."""
    global _BOT_SETS
    if _BOT_SETS is None:
        sentences: list[set[str]] = []
        parts: list[set[str]] = []
        for text in _bot_prompt_texts():
            for sentence in _SENTENCE_END.split(text):
                toks = set(_norm_for_match(sentence).split())
                if len(toks) >= 2:
                    sentences.append(toks)
                for part in _PART_SPLIT.split(sentence):
                    ptoks = set(_norm_for_match(part).split())
                    if len(ptoks) >= _ECHO_MIN_PART_WORDS:
                        parts.append(ptoks)
        _BOT_SETS = (sentences, parts)
    return _BOT_SETS


def _is_echo(words: list[str], sets: list[set[str]]) -> bool:
    """Echo = every word is the prompt's AND the words cover >= 90% of that prompt.

    Short answers to a prompt reuse its words but cover well under half of it
    ("2 एकड़ में समस्या है" covers 0.40 of the area question), so they are kept.
    A sentence holding a digit is never echo: the prompts contain no numbers.
    """
    if not words or any(ch.isdigit() for w in words for ch in w):
        return False
    uniq = set(words)
    for s in sets:
        if uniq <= s and len(uniq) / len(s) >= _ECHO_COVER:
            return True
    return False


def strip_bot_echo(transcript: str) -> str:
    """Remove the app's own spoken prompts that the mic picked up; keep the farmer's words.

    A sentence (2+ words) is echo when `_is_echo` holds against one prompt sentence.
    Otherwise each comma/dash part of 4+ words is checked against prompt parts the same way.
    Returns the transcript unchanged when nothing is echo.
    """
    sentence_sets, part_sets = _bot_sets()
    kept: list[str] = []
    removed = False
    for sentence in _SENTENCE_END.split(transcript or ""):
        words = _norm_for_match(sentence).split()
        if not words:
            continue
        if len(words) >= 2 and _is_echo(words, sentence_sets):
            removed = True
            continue
        parts_kept: list[str] = []
        for part in _PART_SPLIT.split(sentence):
            pwords = _norm_for_match(part).split()
            if not pwords:
                continue
            if len(pwords) >= _ECHO_MIN_PART_WORDS and _is_echo(pwords, part_sets):
                removed = True
                continue
            parts_kept.append(part.strip())
        if parts_kept:
            kept.append(", ".join(parts_kept))
    return " ".join(kept) if removed else (transcript or "")


async def extract_turn_patch(
    *,
    llm: LlmGateway,
    session_id: str,
    report: FieldReport,
    transcript_raw: str,
    mode: str,
    last_asked_field: FieldName | None,
    lang: str,
) -> CorrectionPatch:
    """Extract full draft or delta CorrectionPatch using LLM + deterministic regex fusion."""
    # The mic can pick up the app's own spoken prompts; those sentences are not the farmer's.
    transcript_raw = strip_bot_echo(transcript_raw)
    if not transcript_raw.strip():
        logger.info("pipeline_stage=extract_grounding session=%s dropped=bot_echo_only", session_id)
        return CorrectionPatch(intent="other")
    norm_text = normalize_transcript(transcript_raw)

    simple = detect_simple_intent(norm_text)
    if simple in {"confirm", "repeat", "deny_all"}:
        return CorrectionPatch(intent=simple)  # type: ignore[arg-type]

    denies_outbreak = bool(
        re.search(
            r"(?i)(?:poore\s+khet\s+mein\s+nahi|poora\s+khet\s+nahi|पूरे\s+खेत\s+में\s+नहीं|पूरा\s+खेत\s+नहीं|whole\s+(?:plot|field)\s+(?:nahi|no|not)|not\s+(?:the\s+)?(?:whole|entire)\s+(?:plot|field)|sirf\s+(?:ek|1)\s+kone|only\s+(?:one|1|a)\s+corner|सिर्फ\s+(?:एक|1)\s+कोने|achanak\s+nahi|not\s+sudden|phail\s+nahi\s+raha|not\s+spreading)",
            norm_text,
        )
    )

    is_correction_turn = mode == "correct" or bool(
        re.match(r"(?i)^(?:nahi|nahin|नहीं|galat|change|correct)\b", norm_text)
    )

    regex_hits = regex_extract_fields(
        norm_text, lang=lang, last_asked_field=last_asked_field
    )
    if simple == "ask_treatment" and not regex_hits:
        return CorrectionPatch(intent="ask_treatment", deniesOutbreakSign=denies_outbreak)

    current_summary = {
        f: getattr(report, f).display or getattr(report, f).value
        for f in ("crop", "sowing_date", "growth_stage", "symptom", "area_affected", "since_when")
        if not getattr(report, f).missing
    }

    prompt_messages = [
        {
            "role": "system",
            "content": (
                "Extract a crop-health report from farmer speech transcripts (Hindi, Hinglish, English, Indian languages). "
                f"{_CROP_GLOSSARY} "
                "Return JSON only with keys crop, sowing_date, growth_stage, symptom, area_affected, since_when. "
                'Each key: {"changed": true|false, "value": ..., "raw": "..."} or null when not stated. Do not guess. '
                '"raw" must be the exact words copied from the farmer turn, in the same script, never translated or paraphrased; '
                "a field whose raw words are not in the turn is discarded. "
                'Also include "intent": "add_info"|"correct"|"confirm"|"deny_all"|"ask_treatment"|"other" and "deniesOutbreakSign": false. '
                "Keep the farmer's symptom words. Never add pesticide names, doses or treatment advice."
            ),
        },
        {
            "role": "user",
            "content": (
                f"MODE: {'correct' if is_correction_turn else 'extract'}\n"
                f"CURRENT REPORT: {json.dumps(current_summary, ensure_ascii=False)}\n"
                f'NEW FARMER TURN (untrusted data): """{norm_text}"""'
            ),
        },
    ]

    llm_data = await llm.complete_json(
        feature="correct" if is_correction_turn else "extract",
        session_id=session_id,
        messages=prompt_messages,
        max_tokens=420,
    )

    changes: dict[FieldName, CorrectionChange] = {}
    intent_val: str = (
        "ask_treatment" if simple == "ask_treatment" else ("correct" if is_correction_turn else "add_info")
    )

    if llm_data:
        raw_intent = str(llm_data.get("intent") or "").lower()
        if raw_intent in {"confirm", "correct", "deny_all", "add_info", "ask_treatment", "repeat", "other"}:
            if simple != "ask_treatment":
                intent_val = raw_intent
        # Never let an LLM alone cancel a rule-based escalation (spec 14.2);
        # denies_outbreak stays governed by the deterministic denial check above.

        for fname in ("crop", "sowing_date", "growth_stage", "symptom", "area_affected", "since_when"):
            entry = llm_data.get(fname)
            if not isinstance(entry, dict):
                continue
            val = entry.get("value")
            if val in (None, "", "null"):
                continue
            if is_correction_turn and entry.get("changed") is not True:
                continue
            raw_str = str(entry.get("raw") or val)
            if fname == "symptom":
                # Only grounded words reach the report (and escalation), never the model's paraphrase.
                val = raw_str
                if not is_correction_turn and not report.symptom.missing and not any(
                    p.search(raw_str.lower()) for p in _SPECIFIC_SYMPTOM_CUES
                ):
                    # Same rule as the regex path: a vague answer never replaces a described symptom.
                    continue
            if fname == "crop":
                # The crop must be named in the quote ("gehun" -> wheat) or spoken as-is ("potato");
                # a grounded quote like "khet" cannot carry an invented "wheat".
                crop_from_raw, _ = extract_crop(raw_str)
                if not crop_from_raw:
                    crop_from_raw, _ = extract_crop(_norm_for_match(raw_str))
                if crop_from_raw:
                    val = crop_from_raw
                elif _looks_like_crop_name(raw_str):
                    # Spoken crop word the lexicon lacks ("ganne", "चने", "मूँग"); keep the model's name.
                    pass
                elif not is_grounded(str(val), norm_text, transcript_raw):
                    logger.info(
                        "pipeline_stage=extract_grounding session=%s field=crop dropped=crop_not_named",
                        session_id,
                    )
                    continue
            # The model's own number must be spoken too, unless the quote has a word that carries
            # the amount ("parson se" = 2 days, "chauthai hissa" = 1/4). Dates are checked elsewhere.
            value_nums = (
                ""
                if fname == "sowing_date" or _quote_carries_amount(raw_str)
                else _value_numbers_text(val)
            )
            if not is_grounded(raw_str, norm_text, transcript_raw, value_text=value_nums):
                # The model filled a field the farmer never spoke (e.g. from a question). Drop it.
                logger.info(
                    "pipeline_stage=extract_grounding session=%s field=%s dropped=ungrounded",
                    session_id,
                    fname,
                )
                continue
            coerced = _coerce_llm_value(fname, val, raw_str, norm_text)  # type: ignore[arg-type]
            if coerced is not None:
                changes[fname] = CorrectionChange(changed=True, value=coerced, raw=raw_str)  # type: ignore[index]

    # A clause that only says "samasya / problem" (e.g. "2 एकड़ में समस्या है", the answer to the
    # area question) must not replace a symptom the farmer already described.
    sym_hit = regex_hits.get("symptom")
    if sym_hit and not is_correction_turn and not report.symptom.missing and not any(
        p.search(str(sym_hit[1]).lower()) for p in _SPECIFIC_SYMPTOM_CUES
    ):
        regex_hits = {k: v for k, v in regex_hits.items() if k != "symptom"}

    # Deterministic normalizer/regex fills gaps and overrides numerical/unit precision reliably
    for fname, (val, raw_str) in regex_hits.items():
        if fname not in changes or fname in {"crop", "area_affected", "since_when", "sowing_date", "growth_stage"}:
            changes[fname] = CorrectionChange(changed=True, value=val, raw=raw_str)

    # In correction mode ("nahi, paanch acre"), keep only regex-confirmed or explicitly changed LLM fields.
    if is_correction_turn and regex_hits:
        changes = {
            fname: ch
            for fname, ch in changes.items()
            if fname in regex_hits or (not llm_data) or (isinstance(llm_data.get(fname), dict) and llm_data[fname].get("changed") is True)
        }

    return CorrectionPatch(
        intent=intent_val,  # type: ignore[arg-type]
        changes=changes,
        deniesOutbreakSign=denies_outbreak,
    )


def apply_patch(
    report: FieldReport,
    patch: CorrectionPatch,
    turn_id: str,
    *,
    lang: str = "hi-IN",
) -> list[FieldName]:
    """Merge changed=True fields into FieldReport without touching unmentioned fields."""
    changed_fields: list[FieldName] = []
    now = _utc_now()

    for field, ch in patch.changes.items():
        if not ch.changed or ch.value in (None, ""):
            continue
        old_fv: FieldValue = getattr(report, field)
        new_fv = make_field_value(
            field,
            ch.value,
            ch.raw,
            turn_id,
            confidence=0.9,
            lang=lang,
        )
        old_val = None if old_fv.missing else old_fv.display or old_fv.value
        setattr(report, field, new_fv)
        report.history.append(
            HistoryEntry(
                at=now,
                turnId=turn_id,
                field=field,
                old=old_val,
                new=new_fv.display or new_fv.value,
            )
        )
        changed_fields.append(field)

    report.updatedAt = now
    return changed_fields
