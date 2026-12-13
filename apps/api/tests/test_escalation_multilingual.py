"""Multilingual recall guards + first-sign escalation through the dialogue manager."""

import json
from pathlib import Path

import pytest

from app.escalation import build_escalation_decision
from app.normalize import normalize_transcript
from app.schemas import FieldReport
from tests.test_dialog_and_store import _make_dialog

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures"


def _report() -> FieldReport:
    return FieldReport(reportId="t", sessionId="t", farmerRef="SYN-T", createdAt="2026-12-13T00:00:00Z", updatedAt="2026-12-13T00:00:00Z")


def _cases(name: str, expect: bool):
    data = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    return [c for c in data if c["expect"] is expect]


@pytest.mark.parametrize("case", _cases("escalation_heldout.json", True) + [c for c in _cases("escalation_eval.json", True) if c["lang"] not in {"en", "hi", "hinglish"}], ids=lambda c: c["id"])
def test_multilingual_phrases_escalate(case: dict) -> None:
    dec = build_escalation_decision(full_text=normalize_transcript(case["text"]), report=_report(), lang="hi-IN")
    assert dec.escalate, case["text"]


@pytest.mark.parametrize("case", _cases("escalation_heldout.json", False), ids=lambda c: c["id"])
def test_localized_phrases_stay_quiet(case: dict) -> None:
    dec = build_escalation_decision(full_text=normalize_transcript(case["text"]), report=_report(), lang="hi-IN")
    assert not dec.escalate, case["text"]


async def test_escalates_on_first_sign_in_first_turn(tmp_path: Path) -> None:
    dialog, _ = _make_dialog(tmp_path)
    v = await dialog.process_turn(
        session_id=None,
        transcript_raw="Poore khet mein patte peele ho gaye hain",
        stt_path="stream",
        lang="hi-IN",
    )
    assert v.report.escalation.escalate
    assert v.state == "ESCALATED"
    assert v.questionsAsked == 0  # escalation message first, no intake question in the way
