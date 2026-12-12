"""Tests for multi-turn dialogue state machine, delta corrections, and SQLite officer queue."""

from pathlib import Path

from app.config import Settings
from app.dialog import DialogManager
from app.llm import LlmGateway
from app.store import ReportStore


def _make_dialog(tmp_path: Path) -> tuple[DialogManager, ReportStore]:
    cfg = Settings(
        SQLITE_PATH=tmp_path / "reports.db",
        FIXTURES_DIR=Path(__file__).resolve().parents[3] / "fixtures",
        DEMO_MODE=True,
        AWS_BEDROCK_ENABLED=False,
    )
    store = ReportStore(cfg.SQLITE_PATH)
    llm = LlmGateway(cfg)
    return DialogManager(cfg, store, llm), store


async def test_full_demo_script_and_delta_correction_preserves_other_fields(tmp_path: Path) -> None:
    dialog, store = _make_dialog(tmp_path)

    # Turn 1: Farmer describes all 6 fields in Hinglish
    v1 = await dialog.process_turn(
        session_id=None,
        transcript_raw=(
            "Mera dhan hai, pandrah November ko boya tha, ab tillering stage hai, "
            "patte peele ho rahe hain, do acre mein, teen hafte se."
        ),
        stt_path="stream",
        lang="hi-IN",
    )
    assert v1.report.crop.value == "rice"
    assert v1.report.growth_stage.value == "tillering"
    assert v1.report.area_affected.value.amount == 2.0
    assert v1.report.area_affected.value.unit == "acre"
    assert v1.report.since_when.value.amount == 3.0
    assert v1.report.since_when.value.unit == "week"
    assert v1.report.sowing_date.value.iso == "2026-11-15"
    assert v1.state in {"CONFIRMING", "READBACK"}

    # Turn 2: Voice correction "Nahi, paanch acre" changes ONLY area_affected
    v2 = await dialog.process_turn(
        session_id=v1.sessionId,
        transcript_raw="Nahi, paanch acre",
        stt_path="stream",
        lang="hi-IN",
    )
    assert v2.changedFields == ["area_affected"]
    assert v2.report.area_affected.value.amount == 5.0
    assert v2.report.crop.value == "rice"
    assert v2.report.growth_stage.value == "tillering"
    assert v2.report.since_when.value.amount == 3.0
    assert any(h.field == "area_affected" for h in v2.report.history)

    # Turn 3: Confirm -> logged
    v3 = await dialog.process_turn(
        session_id=v1.sessionId,
        transcript_raw="Haan, sahi hai",
        stt_path="stream",
        lang="hi-IN",
    )
    assert v3.state == "LOGGED"
    assert v3.report.status == "logged"
    assert v3.report.escalation.flagged is False

    # Turn 4: New escalated session + treatment question deflection
    e1 = await dialog.process_turn(
        session_id=None,
        transcript_raw="Dhan ke poore khet mein patte peele pad gaye hain aur tezi se phail raha hai.",
        stt_path="stream",
        lang="hi-IN",
    )
    assert e1.report.escalation.flagged is True
    assert e1.state == "ESCALATED"

    e2 = await dialog.process_turn(
        session_id=e1.sessionId,
        transcript_raw="Kaunsi dawa daalein?",
        stt_path="stream",
        lang="hi-IN",
    )
    assert "dawa" not in e2.reply.text.lower()
    assert "कृषि अधिकारी" in e2.reply.text or "agriculture officer" in e2.reply.text.lower()

    # Officer queue returns flagged report FIRST
    reports = store.list_reports()
    assert len(reports) == 2
    assert reports[0].reportId == e1.report.reportId
    assert reports[0].escalation.flagged is True
    assert reports[0].farmerRef.startswith("SYN-FARMER-")


async def test_missing_fields_are_never_guessed_and_asks_at_most_two_questions(tmp_path: Path) -> None:
    dialog, _ = _make_dialog(tmp_path)

    v1 = await dialog.process_turn(
        session_id=None,
        transcript_raw="Dhan mein keede lage hain.",
        stt_path="text",
        lang="hi-IN",
    )
    assert v1.report.crop.value == "rice"
    assert v1.report.area_affected.missing is True
    assert v1.report.sowing_date.missing is True
    assert v1.state == "COLLECTING"
    assert v1.questionsAsked == 1
