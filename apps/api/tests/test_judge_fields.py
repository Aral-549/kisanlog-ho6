"""Session JSON carries what the web judge view and shaky-value highlight need."""

from pathlib import Path

from tests.test_dialog_and_store import _make_dialog


async def test_session_json_has_shaky_fields_timing_and_rule(tmp_path: Path) -> None:
    dialog, _ = _make_dialog(tmp_path)
    v = await dialog.process_turn(
        session_id=None, stt_path="text", lang="en-IN",
        transcript_raw="wheat, 80 acres, yellow leaves for 3 days, a swarm of locusts landed",
    )
    data = v.model_dump(mode="json")
    assert data["shakyFields"] == ["area_affected"]
    assert isinstance(data["processingMs"], int) and data["processingMs"] >= 0
    assert data["lastTurn"]["transcriptRaw"] and data["lastTurn"]["transcriptNormalized"]
    assert data["report"]["escalation"]["matchedRules"]


async def test_normal_report_has_no_shaky_fields(tmp_path: Path) -> None:
    dialog, _ = _make_dialog(tmp_path)
    v = await dialog.process_turn(session_id=None, stt_path="text", lang="en-IN", transcript_raw="wheat, 2 acres, yellow leaves for 3 days")
    assert v.model_dump(mode="json")["shakyFields"] == []
