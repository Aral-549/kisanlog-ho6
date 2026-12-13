"""Fixed multilingual response templates (zero free-form LLM text spoken directly)."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from app.schemas import FieldName, FieldReport

_I18N_PATH = Path(__file__).resolve().parent / "templates_i18n.json"


@lru_cache(maxsize=1)
def _i18n() -> dict[str, dict[str, str]]:
    return json.loads(_I18N_PATH.read_text(encoding="utf-8"))


def _tr(lang: str, key: str) -> str | None:
    """Template text for bn/mr/ta/te/kn/gu/ml/pa/or; None means use the Hindi/English paths."""
    return _i18n().get(lang.lower().split("-")[0], {}).get(key)


def _is_hi(lang: str) -> bool:
    return lang.lower().startswith("hi")


def get_greeting(lang: str = "hi-IN") -> str:
    if (t := _tr(lang, "greeting")) is not None:
        return t
    if _is_hi(lang):
        return "नमस्ते! अपनी फसल की समस्या बताएं — कौन सी फसल है, लक्षण क्या हैं, और कितने हिस्से में समस्या है?"
    return "Hello! Describe your crop problem — which crop, what symptoms you see, and how much area is affected."


def get_escalation_message(lang: str = "hi-IN") -> str:
    if (t := _tr(lang, "escalation")) is not None:
        return t
    if _is_hi(lang):
        return (
            "कृपया अभी अपने स्थानीय कृषि अधिकारी से संपर्क करें। "
            "आपकी बताई समस्या की समीक्षा के लिए आपकी रिपोर्ट पर एक संकेत लगाया गया है। "
            "यह निदान नहीं है और किसी अधिकारी को सूचना नहीं भेजी गई है।"
        )
    return (
        "Please contact your local agriculture officer now. "
        "Your report is flagged for agriculture officer review. "
        "This is not a diagnosis, and no notification has been sent."
    )


def get_non_escalated_close(lang: str = "hi-IN") -> str:
    if (t := _tr(lang, "close")) is not None:
        return t
    if _is_hi(lang):
        return "आपकी रिपोर्ट दर्ज हो गई है। ज़रूरत हो तो अपने स्थानीय कृषि अधिकारी से सलाह ले सकते हैं।"
    return "Your report has been logged. You can consult your local agriculture officer if needed."


def get_deflection_reply(lang: str = "hi-IN") -> str:
    if (t := _tr(lang, "deflection")) is not None:
        return t
    if _is_hi(lang):
        return "मैं दवा या उपचार की सलाह नहीं दे सकता। कृपया अपने स्थानीय कृषि अधिकारी से सलाह लें।"
    return "I can't give medicine or treatment advice. Please consult your local agriculture officer."


def get_didnt_hear_reply(lang: str = "hi-IN") -> str:
    if (t := _tr(lang, "didnt_hear")) is not None:
        return t
    if _is_hi(lang):
        return "माफ़ करें, आपकी आवाज़ साफ नहीं आई। कृपया बटन दबाकर फिर से बोलें।"
    return "Sorry, I did not catch that clearly. Please press the button and try speaking again."


def get_deny_all_reply(lang: str = "hi-IN") -> str:
    if (t := _tr(lang, "deny_all")) is not None:
        return t
    if _is_hi(lang):
        return "कौनसी जानकारी गलत है? कृपया फसल, क्षेत्र, समय या लक्षण सुधारकर बताएं।"
    return "Which detail is wrong? Please tell me the corrected crop, area, duration, or symptom."


def get_missing_field_question(field: FieldName, lang: str = "hi-IN") -> str:
    if (t := _tr(lang, f"q_{field}")) is not None:
        return t
    if _is_hi(lang):
        return {
            "symptom": "फसल में मुख्य लक्षण क्या दिख रहे हैं?",
            "crop": "यह किस फसल की बात हो रही है?",
            "area_affected": "कितने क्षेत्र में यह समस्या है — जैसे एकड़ या बीघा?",
            "since_when": "यह समस्या कितने दिनों या हफ्तों से है?",
            "growth_stage": "फसल अभी किस अवस्था में है — जैसे पौध, कल्ले या फूल?",
            "sowing_date": "फसल की बुवाई कब की गई थी?",
        }[field]
    return {
        "symptom": "What main symptoms are you seeing on the crop?",
        "crop": "Which crop is affected?",
        "area_affected": "How much area is affected, for example in acres or bigha?",
        "since_when": "Since when have you noticed this problem?",
        "growth_stage": "What growth stage is the crop in right now?",
        "sowing_date": "When was the crop sown?",
    }[field]


def _disp(val: str | None, lang: str) -> str:
    if val and val.strip():
        return val.strip()
    if (t := _tr(lang, "unknown")) is not None:
        return t
    return "पता नहीं" if _is_hi(lang) else "unknown"


def get_full_readback(report: FieldReport, lang: str = "hi-IN") -> str:
    crop = _disp(report.crop.display or report.crop.value, lang)
    sowing = _disp(report.sowing_date.display, lang)
    stage = _disp(report.growth_stage.display or report.growth_stage.value, lang)
    symptom = _disp(report.symptom.display or report.symptom.value, lang)
    area = _disp(report.area_affected.display, lang)
    since = _disp(report.since_when.display, lang)

    if _tr(lang, "logged") is not None:
        fields = [("crop", crop), ("sowing_date", sowing), ("growth_stage", stage),
                  ("symptom", symptom), ("area_affected", area), ("since_when", since)]
        body = ", ".join(f"{_tr(lang, 'label_' + k)} {v}" for k, v in fields)
        return f"{_tr(lang, 'logged')} {body}। {_tr(lang, 'ask_ok')}"

    if _is_hi(lang):
        return (
            f"मैंने यह दर्ज किया है: फसल {crop}, बुवाई {sowing}, अवस्था {stage}, "
            f"लक्षण {symptom}, प्रभावित क्षेत्र {area}, समय {since}। क्या यह सही है?"
        )
    return (
        f"I logged: crop {crop}, sown {sowing}, stage {stage}, "
        f"symptom {symptom}, area affected {area}, since {since}. Is this correct?"
    )


def get_case_receipt(report: FieldReport, case_no: str, escalated: bool, lang: str = "hi-IN") -> str:
    """Short shareable proof of a logged report (contracts/field-radar.md R12). No advice."""
    crop = _disp(report.crop.display or report.crop.value, lang)
    area = _disp(report.area_affected.display, lang)
    symptom = _disp(report.symptom.display or report.symptom.value, lang)
    since = _disp(report.since_when.display, lang)
    day = (report.updatedAt or report.createdAt or "")[:10]
    if _is_hi(lang):
        status = "अधिकारी समीक्षा के लिए चिह्नित" if escalated else "दर्ज"
        tail = " यह निदान नहीं है।" if escalated else ""
        return (
            f"केस #{case_no} · {crop} · {area} · {status}। "
            f"लक्षण: {symptom}। समय: {since}। तारीख: {day}। किसान: {report.farmerRef}।{tail}"
        )
    status = "Escalated" if escalated else "Logged"
    tail = " Flagged for officer review; this is not a diagnosis." if escalated else ""
    return (
        f"Case #{case_no} · {crop} · {area} · {status}. "
        f"Symptom: {symptom}. Since: {since}. Date: {day}. Farmer: {report.farmerRef}.{tail}"
    )


def get_delta_readback(
    report: FieldReport,
    changed_fields: list[FieldName],
    lang: str = "hi-IN",
) -> str:
    labels_hi: dict[FieldName, str] = {
        "crop": "फसल",
        "sowing_date": "बुवाई",
        "growth_stage": "अवस्था",
        "symptom": "लक्षण",
        "area_affected": "प्रभावित क्षेत्र",
        "since_when": "समय",
    }
    labels_en: dict[FieldName, str] = {
        "crop": "crop",
        "sowing_date": "sowing date",
        "growth_stage": "growth stage",
        "symptom": "symptom",
        "area_affected": "area affected",
        "since_when": "duration",
    }
    parts: list[str] = []
    for f in changed_fields:
        fv = getattr(report, f)
        disp = _disp(fv.display or (str(fv.value) if fv.value is not None else None), lang)
        lbl = _tr(lang, f"label_{f}") or (labels_hi[f] if _is_hi(lang) else labels_en[f])
        parts.append(f"{lbl} {disp}")

    joined = ", ".join(parts) if parts else (_tr(lang, "details") or ("जानकारी" if _is_hi(lang) else "details"))
    if _tr(lang, "updated") is not None:
        return f"{_tr(lang, 'updated')} {joined}। {_tr(lang, 'rest_same')} {_tr(lang, 'ask_now')}"
    if _is_hi(lang):
        return f"सुधार दर्ज किया: {joined}। बाकी जानकारी वैसी ही है। क्या अब सही है?"
    return f"Updated: {joined}. The rest stays the same. Is it correct now?"


def get_correction_reply(kind: str, field: FieldName | None, lang: str = "hi-IN") -> str:
    """Reply to a correction that carried no usable value (see app/corrections.py)."""
    if kind == "which":
        if (t := _tr(lang, "fix_which")) is not None:
            return t
        if _is_hi(lang):
            return "आप किसे सुधारना चाहते हैं — प्रभावित क्षेत्र, या कितने दिनों से समस्या है?"
        return "Which one should I correct — the area affected, or how long it has been?"
    assert field is not None
    key = "fix_vague" if kind == "vague" else "fix_ack"
    if (t := _tr(lang, key)) is not None:
        prefix = t
    elif _is_hi(lang):
        prefix = "कृपया सही संख्या बताइए ताकि मैं सुधार सकूं।" if kind == "vague" else "ठीक है, इसे सुधारते हैं।"
    else:
        prefix = (
            "Please give me the exact figure so I can correct it." if kind == "vague"
            else "Okay, let's correct that."
        )
    return f"{prefix} {get_missing_field_question(field, lang)}"


def get_shaky_note(report: FieldReport, fields: list[FieldName], lang: str = "hi-IN") -> str:
    """One extra sentence asking the farmer to double-check doubtful values."""
    if not fields:
        return ""
    labels_hi = {"crop": "फसल", "sowing_date": "बुवाई", "growth_stage": "अवस्था",
                 "symptom": "लक्षण", "area_affected": "प्रभावित क्षेत्र", "since_when": "समय"}
    labels_en = {"crop": "crop", "sowing_date": "sowing date", "growth_stage": "growth stage",
                 "symptom": "symptom", "area_affected": "area affected", "since_when": "duration"}
    parts = []
    for f in fields:
        fv = getattr(report, f)
        disp = _disp(fv.display or (str(fv.value) if fv.value is not None else None), lang)
        lbl = _tr(lang, f"label_{f}") or (labels_hi[f] if _is_hi(lang) else labels_en[f])
        parts.append(f"{lbl} {disp}")
    head = _tr(lang, "shaky") or ("कृपया दोबारा जांचें:" if _is_hi(lang) else "Please double-check:")
    return f"{head} {', '.join(parts)}।" if lang.split("-")[0] != "en" else f"{head} {', '.join(parts)}."
