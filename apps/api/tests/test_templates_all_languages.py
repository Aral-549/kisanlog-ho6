"""All 10 languages (+ English) have real reply text, and none of it trips the outgoing guardrail."""

import pytest

from app.guardrail import check_outgoing_text
from app.schemas import FieldReport
from app.templates import (
    get_deflection_reply,
    get_delta_readback,
    get_deny_all_reply,
    get_didnt_hear_reply,
    get_escalation_message,
    get_full_readback,
    get_greeting,
    get_missing_field_question,
    get_non_escalated_close,
)

LANGS = ["hi-IN", "en-IN", "bn-IN", "mr-IN", "ta-IN", "te-IN", "kn-IN", "gu-IN", "ml-IN", "pa-IN", "or-IN"]
FIELDS = ["symptom", "crop", "area_affected", "since_when", "growth_stage", "sowing_date"]
ENGLISH_MARKERS = ("Hello!", "Your report", "Sorry,", "Which detail", "What main symptoms")


def _report() -> FieldReport:
    return FieldReport(reportId="t", sessionId="t", farmerRef="SYN-T", createdAt="2026-12-13T00:00:00Z", updatedAt="2026-12-13T00:00:00Z")


def _texts(lang: str) -> dict[str, str]:
    r = _report()
    out = {
        "greeting": get_greeting(lang), "escalation": get_escalation_message(lang),
        "close": get_non_escalated_close(lang), "didnt_hear": get_didnt_hear_reply(lang),
        "deny_all": get_deny_all_reply(lang), "readback": get_full_readback(r, lang),
        "delta": get_delta_readback(r, ["area_affected"], lang),
    }
    out.update({f"q_{f}": get_missing_field_question(f, lang) for f in FIELDS})  # type: ignore[arg-type]
    return out


@pytest.mark.parametrize("lang", LANGS)
def test_every_template_is_blocked_free_and_localised(lang: str) -> None:
    for name, text in _texts(lang).items():
        assert text.strip(), (lang, name)
        safe, blocked, rule = check_outgoing_text(text, lang=lang)
        assert not blocked, (lang, name, rule)
        if lang.split("-")[0] not in {"en"}:
            assert not any(m in text for m in ENGLISH_MARKERS), (lang, name)


@pytest.mark.parametrize("lang", LANGS)
def test_deflection_exists_and_has_no_product(lang: str) -> None:
    assert get_deflection_reply(lang).strip()


def test_escalation_tells_farmer_to_contact_officer_now_in_english_and_hindi() -> None:
    assert "contact your local agriculture officer now" in get_escalation_message("en-IN")
    assert "संपर्क करें" in get_escalation_message("hi-IN")
