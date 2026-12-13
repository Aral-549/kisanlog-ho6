"""Corrections without a usable value: field-named, vague, ambiguous, and mid-read-back."""

from pathlib import Path

import pytest

from app.corrections import detect_clarification
from app.normalize import normalize_transcript
from app.templates import get_correction_reply, get_missing_field_question
from tests.test_dialog_and_store import _make_dialog

HI_BASE = "mere gehun ke khet mein paanch acre mein patte peele hain, teen din se, Diwali ke baad boya tha"
EN_BASE = "wheat, 5 acres, yellow leaves for 3 days"
LANGS = ["hi-IN", "en-IN", "bn-IN", "mr-IN", "ta-IN", "te-IN", "kn-IN", "gu-IN", "ml-IN", "pa-IN", "or-IN"]


async def _session(tmp_path: Path, first: str, lang: str):
    dialog, _ = _make_dialog(tmp_path)
    v = await dialog.process_turn(session_id=None, transcript_raw=first, stt_path="text", lang=lang)
    return dialog, v


async def _say(dialog, v, text: str, lang: str):
    return await dialog.process_turn(session_id=v.sessionId, transcript_raw=text, stt_path="text", lang=lang)


@pytest.mark.parametrize(
    "text,kind,field",
    [
        ("sowing date galat hai", "named", "sowing_date"),
        ("बुवाई की तारीख गलत है", "named", "sowing_date"),
        ("the area is wrong", "named", "area_affected"),
        ("rakba galat hai", "named", "area_affected"),
        ("area thoda kam hai", "vague", "area_affected"),
        ("एरिया थोड़ा कम है", "vague", "area_affected"),
        ("galat hai, do hai", "which", None),
        ("नहीं दो", None, None),  # bare "nahi 2" is handled by the extractor, not here
    ],
)
def test_detect_clarification(text: str, kind: str | None, field: str | None) -> None:
    c = detect_clarification(normalize_transcript(text))
    if kind is None:
        assert c is None or c.kind == "which"
    else:
        assert c is not None and (c.kind, c.field) == (kind, field)


def test_value_with_unit_is_not_a_clarification() -> None:
    assert detect_clarification(normalize_transcript("galat hai, do acre hai")) is None
    assert detect_clarification(normalize_transcript("wrong, 2 acres")) is None


async def test_named_without_value_asks_only_that_field(tmp_path: Path) -> None:
    dialog, v = await _session(tmp_path, HI_BASE, "hi-IN")
    v2 = await _say(dialog, v, "sowing date galat hai", "hi-IN")
    assert v2.reply.text == get_correction_reply("named", "sowing_date", "hi-IN")
    assert v2.lastAskedField == "sowing_date"
    assert v2.report.area_affected.display == "5 acre"  # nothing else touched
    v3 = await _say(dialog, v2, "last month boya tha", "hi-IN")
    assert v3.report.sowing_date.display == "last month"
    assert v3.report.area_affected.display == "5 acre"


async def test_vague_asks_for_exact_figure_and_keeps_value(tmp_path: Path) -> None:
    dialog, v = await _session(tmp_path, EN_BASE, "en-IN")
    v2 = await _say(dialog, v, "the area is a bit less", "en-IN")
    assert "exact figure" in v2.reply.text
    assert v2.report.area_affected.display == "5 acre"
    v3 = await _say(dialog, v2, "2 acres", "en-IN")
    assert v3.report.area_affected.display == "2 acre"


async def test_ambiguous_number_then_field_applies_number(tmp_path: Path) -> None:
    dialog, v = await _session(tmp_path, HI_BASE, "hi-IN")
    v2 = await _say(dialog, v, "galat hai, do hai", "hi-IN")
    assert v2.reply.text == get_correction_reply("which", None, "hi-IN")
    assert v2.report.area_affected.display == "5 acre"
    v3 = await _say(dialog, v2, "area", "hi-IN")
    assert v3.report.area_affected.display == "2 acre"
    assert v3.report.since_when.display == "3 day"


async def test_ambiguous_number_then_duration_applies_number(tmp_path: Path) -> None:
    dialog, v = await _session(tmp_path, HI_BASE, "hi-IN")
    v2 = await _say(dialog, v, "galat hai, do hai", "hi-IN")
    v3 = await _say(dialog, v2, "kitne din", "hi-IN")
    assert v3.report.since_when.display == "2 day"
    assert v3.report.area_affected.display == "5 acre"


async def test_correction_during_readback_keeps_state_and_asks(tmp_path: Path) -> None:
    dialog, v = await _session(tmp_path, EN_BASE + ", tillering stage, sown last month", "en-IN")
    v2 = await _say(dialog, v, "ok", "en-IN") if v.state == "COLLECTING" else v
    assert v2.state in {"CONFIRMING", "READBACK", "COLLECTING"}
    before = v2.state
    v3 = await _say(dialog, v2, "area wrong", "en-IN")
    assert v3.reply.text == get_correction_reply("named", "area_affected", "en-IN")
    assert v3.state == before and v3.state != "LOGGED"
    v4 = await _say(dialog, v3, "2 acres", "en-IN")
    assert v4.report.area_affected.display == "2 acre"


async def test_nothing_recorded_means_normal_collection(tmp_path: Path) -> None:
    dialog, v = await _session(tmp_path, "hello", "en-IN")
    v2 = await _say(dialog, v, "the area is wrong", "en-IN")
    assert v2.reply.text != get_correction_reply("named", "area_affected", "en-IN")


async def test_escalation_still_fires_on_a_correction_turn(tmp_path: Path) -> None:
    dialog, v = await _session(tmp_path, EN_BASE, "en-IN")
    v2 = await _say(dialog, v, "area wrong, and a swarm of locusts just landed", "en-IN")
    assert v2.report.escalation.escalate


@pytest.mark.parametrize("lang", LANGS)
def test_correction_replies_exist_and_are_localised(lang: str) -> None:
    from app.guardrail import check_outgoing_text

    for kind, field in [("named", "sowing_date"), ("vague", "area_affected"), ("which", None)]:
        text = get_correction_reply(kind, field, lang)  # type: ignore[arg-type]
        assert text.strip()
        _, blocked, rule = check_outgoing_text(text, lang=lang)
        assert not blocked, (lang, kind, rule)
        if lang.split("-")[0] not in {"en"} and kind == "named":
            assert get_missing_field_question("sowing_date", lang) in text  # type: ignore[arg-type]


@pytest.mark.parametrize("lang", [x for x in LANGS if x not in {"hi-IN", "en-IN"}])
async def test_which_question_in_every_language(tmp_path: Path, lang: str) -> None:
    dialog, v = await _session(tmp_path, HI_BASE, lang)
    if v.report.area_affected.missing and v.report.since_when.missing:
        pytest.skip("fixture sentence not parsed in this language")
    wrong = {"bn-IN": "ভুল, দুই", "mr-IN": "चुकीचे, दोन", "ta-IN": "தவறு, இரண்டு", "te-IN": "తప్పు, రెండు",
             "kn-IN": "ತಪ್ಪು, ಎರಡು", "gu-IN": "ખોટું, બે", "ml-IN": "തെറ്റ്, രണ്ട്", "pa-IN": "ਗਲਤ, ਦੋ",
             "or-IN": "ଭୁଲ, ଦୁଇ"}[lang]
    v2 = await _say(dialog, v, wrong, lang)
    assert v2.reply.text == get_correction_reply("which", None, lang)
