"""Tests for 12-rule outbreak escalation, scope limiters, union logic, and fixtures."""

import json
from pathlib import Path

from app.escalation import build_escalation_decision
from app.normalize import extract_area, normalize_transcript
from app.schemas import FieldReport, FieldValue, SyntheticFarmer

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "synthetic_farmers.json"


def _empty_report() -> FieldReport:
    return FieldReport(
        reportId="rep-test",
        sessionId="sess-test",
        farmerRef="SYN-FARMER-001",
        createdAt="2026-12-12T00:00:00Z",
        updatedAt="2026-12-12T00:00:00Z",
    )


def test_ps1_required_examples_and_hindi_equivalents_escalate() -> None:
    examples = [
        "leaves yellowing across the whole plot",
        "sudden wilting",
        "a pest swarm",
        "Mere dhan ke poore khet mein patte peele pad gaye hain",
        "Makka ke paudhe achanak murjha kar sookh gaye",
        "Khet mein tiddi dal aa gaya hai",
    ]
    for text in examples:
        rep = _empty_report()
        dec = build_escalation_decision(full_text=normalize_transcript(text), report=rep, lang="hi-IN")
        assert dec.escalate is True, f"Missed escalation for: {text}"
        assert dec.flagged is True


def test_localized_corner_issue_does_not_escalate() -> None:
    rep = _empty_report()
    text = "Paanch acre gehun boya tha pandrah November ko, sirf ek kone mein kuch patte peele hain."
    dec = build_escalation_decision(full_text=normalize_transcript(text), report=rep, lang="hi-IN")
    assert dec.escalate is False
    assert dec.flagged is False


def test_synthetic_farmers_fixture_escalation_accuracy() -> None:
    raw = json.loads(FIXTURES.read_text(encoding="utf-8"))
    cases = [SyntheticFarmer.model_validate(item) for item in raw]
    for case in cases:
        if case.id == "SYN-008":
            continue  # Follow-up question tested in dialog suite
        rep = _empty_report()
        norm = normalize_transcript(case.utterance)
        area, area_raw = extract_area(norm)
        if area:
            rep.area_affected = FieldValue(value=area, raw=area_raw, missing=False)
        dec = build_escalation_decision(full_text=norm, report=rep, lang="hi-IN")
        assert dec.escalate is case.expectedEscalation, f"Failed {case.id}: {case.note}"


def test_hybrid_union_rules_llm_bedrock_and_explicit_denial() -> None:
    rep = _empty_report()
    # Rules triggered -> LLM cannot cancel rules
    dec1 = build_escalation_decision(
        full_text="khet mein tiddi dal aa gaya",
        report=rep,
        lang="hi-IN",
        llm_escalate=False,
        llm_confidence=0.1,
    )
    assert dec1.escalate is True
    assert "rules" in dec1.decidedBy

    # Rules quiet -> Bedrock second opinion triggers escalation
    dec2 = build_escalation_decision(
        full_text="fasal thodi kharab lag rahi hai",
        report=rep,
        lang="en-IN",
        bedrock_escalate=True,
        bedrock_rules=["E7"],
    )
    assert dec2.escalate is True
    assert "bedrock" in dec2.decidedBy

    # Explicit denial suppresses stale LLM flag
    dec3 = build_escalation_decision(
        full_text="nahi, poore khet mein nahi, sirf ek kone mein kuch patte peele",
        report=rep,
        lang="hi-IN",
        llm_escalate=True,
        llm_confidence=0.9,
        denies_outbreak=True,
    )
    assert dec3.escalate is False
