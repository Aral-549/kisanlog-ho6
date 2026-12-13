"""Doubtful values are flagged and the read-back asks the farmer to double-check them."""

from pathlib import Path

import pytest

from app.guardrail import check_outgoing_text
from app.schemas import AreaValue, DurationValue, FieldReport, FieldValue
from app.shaky import shaky_fields
from app.templates import get_shaky_note
from tests.test_dialog_and_store import _make_dialog

LANGS = ["hi-IN", "en-IN", "bn-IN", "mr-IN", "ta-IN", "te-IN", "kn-IN", "gu-IN", "ml-IN", "pa-IN", "or-IN"]


def _report(**kw) -> FieldReport:
    r = FieldReport(reportId="t", sessionId="t", farmerRef="SYN-T", createdAt="2026-12-13T00:00:00Z", updatedAt="2026-12-13T00:00:00Z")
    for k, v in kw.items():
        setattr(r, k, v)
    return r


def _area(amount: float, unit: str = "acre") -> FieldValue:
    return FieldValue(value=AreaValue(amount=amount, unit=unit, share_of_plot=None, scope_words=[]),
                      display=f"{amount:g} {unit}", confidence=0.9, missing=False)


def test_normal_area_is_not_shaky() -> None:
    assert shaky_fields(_report(area_affected=_area(5))) == []


@pytest.mark.parametrize("amount,unit", [(80, "acre"), (300, "bigha"), (40, "hectare")])
def test_huge_area_is_shaky(amount: float, unit: str) -> None:
    assert shaky_fields(_report(area_affected=_area(amount, unit))) == ["area_affected"]


def test_low_confidence_is_shaky() -> None:
    fv = FieldValue(value="wheat", display="wheat", confidence=0.4, missing=False)
    assert shaky_fields(_report(crop=fv)) == ["crop"]


def test_long_duration_is_shaky() -> None:
    fv = FieldValue(value=DurationValue(amount=90, unit="day"), display="90 day", confidence=0.9, missing=False)
    assert shaky_fields(_report(since_when=fv)) == ["since_when"]


@pytest.mark.parametrize("lang", LANGS)
def test_note_is_localised_and_not_blocked(lang: str) -> None:
    r = _report(area_affected=_area(80))
    note = get_shaky_note(r, ["area_affected"], lang)
    assert note.strip() and "80" in note
    _, blocked, rule = check_outgoing_text(note, lang=lang)
    assert not blocked, (lang, rule)
    assert get_shaky_note(r, [], lang) == ""


async def test_readback_asks_to_double_check_huge_area(tmp_path: Path) -> None:
    dialog, _ = _make_dialog(tmp_path)
    v = await dialog.process_turn(
        session_id=None, stt_path="text", lang="en-IN",
        transcript_raw="wheat, 80 acres, yellow leaves for 3 days, tillering stage, sown last month",
    )
    v = v if v.state != "COLLECTING" else await dialog.process_turn(session_id=v.sessionId, transcript_raw="ok", stt_path="text", lang="en-IN")
    assert "Please double-check" in v.reply.text and "80" in v.reply.text
