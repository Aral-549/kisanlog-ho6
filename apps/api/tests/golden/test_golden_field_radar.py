"""Golden cases for contracts/field-radar.md (R1-R13) plus adversarial edge cases.

Written by the separate test pass: expected values are derived by hand from the contract,
not copied from running the code. Do not edit existing files in tests/golden/.
"""

from __future__ import annotations

import struct
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.audio_quality import pcm16_snr_db, verify_reason
from app.cluster import find_clusters, symptom_keys
from app.config import Settings
from app.dialog import DialogManager
from app.guardrail import check_outgoing_text
from app.llm import LlmGateway
from app.main import create_app
from app.schemas import EscalationDecision, FieldReport, FieldValue
from app.store import ReportStore
from app.templates import get_deflection_reply, get_escalation_message

REPO_ROOT = Path(__file__).resolve().parents[4]
SCENARIO = (
    "Paddy, sowing date 1 November 2026, tillering stage, yellow leaves, "
    "affected area 2 acres, symptoms since 2 weeks."
)
T0 = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
BLOCK_A, BLOCK_B = "SYN-BLOCK-A", "SYN-BLOCK-B"


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _rep(
    n: int,
    farmer: str,
    block: str | None,
    symptom: str | None,
    when: datetime | str,
) -> FieldReport:
    created = when if isinstance(when, str) else when.isoformat()
    sym = (
        FieldValue(value=symptom, display=symptom, missing=False)
        if symptom is not None
        else FieldValue()
    )
    return FieldReport(
        reportId=f"rep-{n}",
        sessionId=f"sess-{n}",
        farmerRef=farmer,
        block=block,
        createdAt=created,
        updatedAt=created,
        symptom=sym,
    )


def _square_frames(amplitude: int, frames: int) -> bytes:
    """20 ms frames (320 samples) of a +A/-A square wave: RMS is exactly A."""
    one = struct.pack("<320h", *[amplitude if i % 2 == 0 else -amplitude for i in range(320)])
    return one * frames


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        SQLITE_PATH=tmp_path / "reports.db",
        FIXTURES_DIR=REPO_ROOT / "fixtures",
        DEMO_MODE=True,
        AWS_BEDROCK_ENABLED=False,
        OFFICER_PASSWORD="a-long-test-password",
    )


def _dialog(tmp_path: Path) -> tuple[DialogManager, ReportStore]:
    cfg = _settings(tmp_path)
    store = ReportStore(cfg.SQLITE_PATH)
    return DialogManager(cfg, store, LlmGateway(cfg)), store


def _client(tmp_path: Path) -> TestClient:
    client = TestClient(create_app(_settings(tmp_path)))
    response = client.post("/api/officer/login", json={"password": "a-long-test-password"})
    assert response.status_code == 200
    return client


def _log_report(client: TestClient, block: str | None, lang: str = "en-IN") -> str:
    body: dict = {"lang": lang}
    if block:
        body["block"] = block
    sid = client.post("/api/session/reset", json=body).json()["sessionId"]
    text = SCENARIO if lang.startswith("en") else SCENARIO.replace("yellow leaves", "पत्ते पीले")
    client.post("/api/turn-text", json={"sessionId": sid, "text": text, "lang": lang})
    confirm = "Yes, correct" if lang.startswith("en") else "हाँ सही है"
    view = client.post("/api/turn-text", json={"sessionId": sid, "text": confirm, "lang": lang}).json()
    assert view["state"] == "LOGGED"
    return sid


# ---------------------------------------------------------------------------
# R1-R6: clusters
# ---------------------------------------------------------------------------


def test_r1_mild_reports_in_same_block_cluster() -> None:
    a = _rep(1, "SYN-FARMER-001", BLOCK_A, "patte peele ho rahe hain", T0)
    b = _rep(2, "SYN-FARMER-002", BLOCK_A, "yellow leaves", T0 + timedelta(hours=10))
    clusters = find_clusters([a, b])
    assert len(clusters) == 1
    c = clusters[0]
    assert c.block == BLOCK_A
    assert c.symptomKey == "yellowing"
    assert sorted(c.farmerRefs) == ["SYN-FARMER-001", "SYN-FARMER-002"]
    assert c.reportIds == ["rep-1", "rep-2"]
    assert c.firstAt == a.createdAt
    assert c.lastAt == b.createdAt


def test_r1_input_order_does_not_matter_and_reports_are_not_mutated() -> None:
    a = _rep(1, "SYN-FARMER-001", BLOCK_A, "yellow leaves", T0)
    b = _rep(2, "SYN-FARMER-002", BLOCK_A, "yellow leaves", T0 + timedelta(hours=1))
    a.escalation = EscalationDecision(escalate=True, level="escalate", flagged=True)
    before = (a.model_dump(), b.model_dump())
    forward = find_clusters([a, b])
    backward = find_clusters([b, a])
    assert [c.reportIds for c in forward] == [c.reportIds for c in backward] == [["rep-1", "rep-2"]]
    assert (a.model_dump(), b.model_dump()) == before  # clusters never change a report's escalation


def test_r2_forty_nine_hours_apart_do_not_cluster() -> None:
    a = _rep(1, "SYN-FARMER-001", BLOCK_A, "yellow leaves", T0)
    b = _rep(2, "SYN-FARMER-002", BLOCK_A, "yellow leaves", T0 + timedelta(hours=49))
    assert find_clusters([a, b]) == []


def test_r2_window_boundary_is_48_hours_inclusive() -> None:
    a = _rep(1, "SYN-FARMER-001", BLOCK_A, "yellow leaves", T0)
    exactly = _rep(2, "SYN-FARMER-002", BLOCK_A, "yellow leaves", T0 + timedelta(hours=48))
    just_over = _rep(3, "SYN-FARMER-002", BLOCK_A, "yellow leaves", T0 + timedelta(hours=48, seconds=1))
    assert len(find_clusters([a, exactly])) == 1
    assert find_clusters([a, just_over]) == []


def test_r3_different_blocks_do_not_cluster() -> None:
    a = _rep(1, "SYN-FARMER-001", BLOCK_A, "yellow leaves", T0)
    b = _rep(2, "SYN-FARMER-002", BLOCK_B, "yellow leaves", T0 + timedelta(hours=1))
    assert find_clusters([a, b]) == []


def test_r4_same_farmer_twice_is_not_a_cluster() -> None:
    a = _rep(1, "SYN-FARMER-001", BLOCK_A, "yellow leaves", T0)
    b = _rep(2, "SYN-FARMER-001", BLOCK_A, "yellow leaves", T0 + timedelta(hours=1))
    assert find_clusters([a, b]) == []


@pytest.mark.parametrize(
    "block_a,sym_a,block_b,sym_b",
    [
        (None, "yellow leaves", None, "yellow leaves"),  # no block on either
        (BLOCK_A, "yellow leaves", None, "yellow leaves"),  # one without block
        (BLOCK_A, None, BLOCK_A, None),  # symptom missing on both
        (BLOCK_A, "yellow leaves", BLOCK_A, None),  # symptom missing on one
        (BLOCK_A, "", BLOCK_A, "   "),  # blank symptom text
    ],
)
def test_r5_reports_without_block_or_symptom_never_cluster(block_a, sym_a, block_b, sym_b) -> None:
    a = _rep(1, "SYN-FARMER-001", block_a, sym_a, T0)
    b = _rep(2, "SYN-FARMER-002", block_b, sym_b, T0 + timedelta(hours=1))
    assert find_clusters([a, b]) == []


def test_r6_chained_gaps_form_one_cluster() -> None:
    a = _rep(1, "SYN-FARMER-001", BLOCK_A, "yellow leaves", T0)
    b = _rep(2, "SYN-FARMER-002", BLOCK_A, "yellow leaves", T0 + timedelta(hours=40))
    c = _rep(3, "SYN-FARMER-003", BLOCK_A, "yellow leaves", T0 + timedelta(hours=80))
    clusters = find_clusters([c, a, b])
    assert len(clusters) == 1
    assert clusters[0].reportIds == ["rep-1", "rep-2", "rep-3"]
    assert sorted(clusters[0].farmerRefs) == ["SYN-FARMER-001", "SYN-FARMER-002", "SYN-FARMER-003"]


def test_r6_a_gap_over_48h_breaks_the_chain() -> None:
    a = _rep(1, "SYN-FARMER-001", BLOCK_A, "yellow leaves", T0)
    b = _rep(2, "SYN-FARMER-002", BLOCK_A, "yellow leaves", T0 + timedelta(hours=40))
    c = _rep(3, "SYN-FARMER-003", BLOCK_A, "yellow leaves", T0 + timedelta(hours=90))  # gap 50 h
    clusters = find_clusters([a, b, c])
    assert [x.reportIds for x in clusters] == [["rep-1", "rep-2"]]


def test_r6_two_separate_chains_in_one_block_give_two_clusters() -> None:
    reps = [
        _rep(1, "SYN-FARMER-001", BLOCK_A, "yellow leaves", T0),
        _rep(2, "SYN-FARMER-002", BLOCK_A, "yellow leaves", T0 + timedelta(hours=1)),
        _rep(3, "SYN-FARMER-003", BLOCK_A, "yellow leaves", T0 + timedelta(hours=200)),
        _rep(4, "SYN-FARMER-004", BLOCK_A, "yellow leaves", T0 + timedelta(hours=201)),
    ]
    assert sorted(c.reportIds for c in find_clusters(reps)) == [["rep-1", "rep-2"], ["rep-3", "rep-4"]]


def test_different_symptom_groups_in_same_block_do_not_cluster() -> None:
    a = _rep(1, "SYN-FARMER-001", BLOCK_A, "yellow leaves", T0)
    b = _rep(2, "SYN-FARMER-002", BLOCK_A, "paudhe murjha gaye", T0 + timedelta(hours=1))
    assert find_clusters([a, b]) == []


def test_empty_input_gives_no_clusters() -> None:
    assert find_clusters([]) == []


# ---------------------------------------------------------------------------
# R7: symptom keys
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text,key",
    [
        ("पत्ते पीले", "yellowing"),
        ("patte peele ho rahe hain", "yellowing"),
        ("yellow leaves", "yellowing"),
        ("paudhe murjha gaye", "wilting"),
        ("keede lag gaye", "pests"),
        ("tiddi dal", "pests"),
        ("patton mein ched", "holes"),
        ("bhure dhabbe", "spots"),
        ("jhulsa hua", "burn"),
        ("sad gaya", "rot"),
    ],
)
def test_r7_symptom_key_table(text: str, key: str) -> None:
    assert symptom_keys(text) == {key}


def test_r7_unmatched_symptom_keys_by_casefolded_text() -> None:
    assert symptom_keys("Kuch Ajeeb") == {"text:kuch ajeeb"}
    a = _rep(1, "SYN-FARMER-001", BLOCK_A, "Kuch Ajeeb", T0)
    b = _rep(2, "SYN-FARMER-002", BLOCK_A, "kuch ajeeb", T0 + timedelta(hours=1))
    assert [c.symptomKey for c in find_clusters([a, b])] == ["text:kuch ajeeb"]


def test_r7_blank_symptom_has_no_key() -> None:
    assert symptom_keys(None) == set()
    assert symptom_keys("") == set()
    assert symptom_keys("   ") == set()


def test_r7_pesticide_name_in_symptom_text_does_not_change_the_key() -> None:
    assert symptom_keys("Imidacloprid spray yellow leaves") == {"yellowing"}


def test_r7_hindi_with_decomposed_nukta_matches() -> None:
    # ड + nukta written as two code points, the form NFC leaves alone.
    assert symptom_keys("कीड\u093cे लग गए") == {"pests"}
    assert symptom_keys("सड\u093c गया") == {"rot"}


@pytest.mark.xfail(
    strict=True,
    reason="adversarial MINOR-3: precomposed nukta (U+095C) is not matched; text is not NFD-normalised",
)
def test_r7_hindi_with_precomposed_nukta_matches() -> None:
    assert symptom_keys("की\u095cे लग गए") == {"pests"}
    assert symptom_keys("स\u095c गया") == {"rot"}


# ---------------------------------------------------------------------------
# bad timestamps / clock skew
# ---------------------------------------------------------------------------


def test_unparseable_created_at_is_skipped_not_a_crash() -> None:
    bad = _rep(1, "SYN-FARMER-001", BLOCK_A, "yellow leaves", "not-a-time")
    good_a = _rep(2, "SYN-FARMER-002", BLOCK_A, "yellow leaves", T0)
    good_b = _rep(3, "SYN-FARMER-003", BLOCK_A, "yellow leaves", T0 + timedelta(hours=1))
    clusters = find_clusters([bad, good_a, good_b])
    assert [c.reportIds for c in clusters] == [["rep-2", "rep-3"]]
    assert find_clusters([bad, good_a]) == []


def test_naive_and_offset_timestamps_compare_on_one_clock() -> None:
    naive = _rep(1, "SYN-FARMER-001", BLOCK_A, "yellow leaves", "2026-12-01T00:00:00")  # read as UTC
    ist = _rep(2, "SYN-FARMER-002", BLOCK_A, "yellow leaves", "2026-12-01T05:30:00+05:30")  # same instant
    assert len(find_clusters([naive, ist])) == 1


def test_future_and_epoch_extremes_do_not_crash() -> None:
    old = _rep(1, "SYN-FARMER-001", BLOCK_A, "yellow leaves", "0001-01-01T00:00:00")
    far = _rep(2, "SYN-FARMER-002", BLOCK_A, "yellow leaves", "9999-12-31T23:59:59")
    assert find_clusters([old, far]) == []


# ---------------------------------------------------------------------------
# R8: SNR
# ---------------------------------------------------------------------------


def test_r8_loud_tone_over_quiet_background_is_at_least_20_db() -> None:
    # 10 frames at RMS 100 and 10 at RMS 1000: p10 = 100, p90 = 1000 -> 20 dB exactly.
    pcm = _square_frames(100, 10) + _square_frames(1000, 10)
    assert pcm16_snr_db(pcm) == 20.0


def test_r8_tone_over_equal_level_noise_is_under_12_db() -> None:
    # 8 frames at 800 and 12 at 1000: 20*log10(1000/800) = 1.94 -> 1.9 dB.
    pcm = _square_frames(800, 8) + _square_frames(1000, 12)
    assert pcm16_snr_db(pcm) == 1.9
    assert pcm16_snr_db(_square_frames(1000, 20)) == 0.0


def test_r8_fewer_than_ten_frames_is_none() -> None:
    assert pcm16_snr_db(_square_frames(1000, 9)) is None
    assert pcm16_snr_db(_square_frames(100, 5) + _square_frames(1000, 5)) == 20.0  # exactly 10 frames


@pytest.mark.parametrize("pcm", [b"", b"\x01", _square_frames(0, 30)])
def test_r8_empty_odd_and_silent_pcm_is_none(pcm: bytes) -> None:
    assert pcm16_snr_db(pcm) is None


def test_r8_odd_trailing_byte_is_ignored() -> None:
    assert pcm16_snr_db(_square_frames(1000, 20) + b"\x01") == pcm16_snr_db(_square_frames(1000, 20))


def test_r8_full_scale_samples_do_not_overflow() -> None:
    assert pcm16_snr_db(_square_frames(32767, 20)) == 0.0


def test_r8_digital_silence_gaps_with_speech_stay_finite_and_high() -> None:
    value = pcm16_snr_db(_square_frames(0, 4) + _square_frames(1000, 16))
    assert value is not None
    assert 20.0 <= value <= 60.0


@pytest.mark.parametrize(
    "snr,conf,expect_reason",
    [
        (11.9, None, True),
        (12.0, None, False),  # threshold is "< 12"
        (None, 0.59, True),
        (None, 0.6, False),  # threshold is "< 0.6"
        (None, None, False),
        (30.0, 0.95, False),
        (5.0, 0.95, True),
        (30.0, 0.2, True),
    ],
)
def test_r8_verify_reason_thresholds(snr, conf, expect_reason) -> None:
    assert (verify_reason(snr, conf) is not None) is expect_reason


def test_r9_reason_names_the_cause() -> None:
    assert "noisy" in verify_reason(5.0, None).lower()
    assert "confidence" in verify_reason(None, 0.3).lower()


# ---------------------------------------------------------------------------
# R9 / R10: low-confidence flag and correction history
# ---------------------------------------------------------------------------


async def test_r9_noisy_voice_turn_flags_field_and_text_turn_does_not(tmp_path: Path) -> None:
    dm, _ = _dialog(tmp_path)
    voice_sid = dm.create_session(lang="en-IN").session_id
    voice = await dm.process_turn(
        session_id=voice_sid, transcript_raw=SCENARIO, stt_path="rest", lang="en-IN", snr_db=5.0
    )
    area = voice.report.area_affected
    assert not area.missing
    assert area.lowConfidence is True
    assert area.verifyReason and "noisy" in area.verifyReason.lower()
    assert voice.lastTurn.snrDb == 5.0

    text_sid = dm.create_session(lang="en-IN").session_id
    text = await dm.process_turn(
        session_id=text_sid, transcript_raw=SCENARIO, stt_path="text", lang="en-IN", snr_db=5.0, stt_confidence=0.1
    )
    assert text.report.area_affected.lowConfidence is False
    assert text.report.area_affected.verifyReason is None
    assert text.lastTurn.snrDb is None and text.lastTurn.sttConfidence is None


async def test_r9_low_stt_confidence_flags_with_confidence_reason(tmp_path: Path) -> None:
    dm, _ = _dialog(tmp_path)
    sid = dm.create_session(lang="en-IN").session_id
    view = await dm.process_turn(
        session_id=sid, transcript_raw=SCENARIO, stt_path="stream", lang="en-IN", snr_db=40.0, stt_confidence=0.59
    )
    area = view.report.area_affected
    assert area.lowConfidence is True
    assert "confidence" in (area.verifyReason or "").lower()
    assert view.lastTurn.sttConfidence == 0.59


async def test_r9_clean_voice_turn_is_not_flagged(tmp_path: Path) -> None:
    dm, _ = _dialog(tmp_path)
    sid = dm.create_session(lang="en-IN").session_id
    view = await dm.process_turn(
        session_id=sid, transcript_raw=SCENARIO, stt_path="rest", lang="en-IN", snr_db=12.0, stt_confidence=0.6
    )
    assert view.report.area_affected.lowConfidence is False
    assert view.report.area_affected.verifyReason is None


async def test_r10_clean_correction_clears_flag_and_history_keeps_old_value(tmp_path: Path) -> None:
    dm, store = _dialog(tmp_path)
    sid = dm.create_session(lang="en-IN").session_id
    first = await dm.process_turn(
        session_id=sid, transcript_raw=SCENARIO, stt_path="rest", lang="en-IN", snr_db=5.0
    )
    assert first.report.area_affected.lowConfidence is True
    old_display = first.report.area_affected.display
    history_before = [h.model_dump() for h in first.report.history]

    fixed = await dm.process_turn(
        session_id=sid, transcript_raw="No, affected area is 5 acres", stt_path="text", lang="en-IN"
    )
    assert fixed.changedFields == ["area_affected"]
    assert fixed.report.area_affected.lowConfidence is False
    assert fixed.report.area_affected.verifyReason is None
    assert fixed.report.area_affected.value.amount == 5

    history = [h.model_dump() for h in fixed.report.history]
    assert history[: len(history_before)] == history_before  # append-only
    last = history[-1]
    assert last["field"] == "area_affected"
    assert last["old"] == old_display
    assert last["new"] != old_display
    assert store.list_reports()[0].history[-1].old == old_display  # persisted too


async def test_r9_noisy_confirm_turn_does_not_flag_fields_it_did_not_change(tmp_path: Path) -> None:
    dm, _ = _dialog(tmp_path)
    sid = dm.create_session(lang="en-IN").session_id
    await dm.process_turn(session_id=sid, transcript_raw=SCENARIO, stt_path="text", lang="en-IN")
    done = await dm.process_turn(
        session_id=sid, transcript_raw="Yes, correct", stt_path="rest", lang="en-IN", snr_db=3.0
    )
    assert done.state == "LOGGED"
    for name in ("crop", "sowing_date", "growth_stage", "symptom", "area_affected", "since_when"):
        assert getattr(done.report, name).lowConfidence is False, name


def test_r9_rest_clip_computes_snr_from_raw_pcm_and_flags(tmp_path: Path) -> None:
    client = _client(tmp_path)
    sid = client.post("/api/session/reset", json={"lang": "en-IN"}).json()["sessionId"]
    noisy = _square_frames(1000, 20)  # all frames equal -> 0 dB
    with patch("app.main.transcribe_clip_rest", new=AsyncMock(return_value=(SCENARIO, "en-IN"))):
        resp = client.post(
            "/api/stt-clip",
            data={"sessionId": sid, "lang": "en-IN", "isRawPcm": "true"},
            files={"audio_file": ("clip.pcm", noisy, "application/octet-stream")},
        )
    assert resp.status_code == 200
    state = resp.json()["state"]
    assert state["lastTurn"]["snrDb"] == 0.0
    assert state["report"]["area_affected"]["lowConfidence"] is True

    sid2 = client.post("/api/session/reset", json={"lang": "en-IN"}).json()["sessionId"]
    clean = _square_frames(100, 10) + _square_frames(1000, 10)  # 20 dB
    with patch("app.main.transcribe_clip_rest", new=AsyncMock(return_value=(SCENARIO, "en-IN"))):
        resp2 = client.post(
            "/api/stt-clip",
            data={"sessionId": sid2, "lang": "en-IN", "isRawPcm": "true"},
            files={"audio_file": ("clip.pcm", clean, "application/octet-stream")},
        )
    state2 = resp2.json()["state"]
    assert state2["lastTurn"]["snrDb"] == 20.0
    assert state2["report"]["area_affected"]["lowConfidence"] is False


# ---------------------------------------------------------------------------
# R11 / R12: receipt
# ---------------------------------------------------------------------------


def test_r11_receipt_before_logged_is_409_and_unknown_session_is_404(tmp_path: Path) -> None:
    client = _client(tmp_path)
    sid = client.post("/api/session/reset", json={"lang": "en-IN"}).json()["sessionId"]
    assert client.get(f"/api/receipt/{sid}").status_code == 409  # IDLE
    client.post("/api/turn-text", json={"sessionId": sid, "text": SCENARIO, "lang": "en-IN"})
    r = client.get(f"/api/receipt/{sid}")  # CONFIRMING
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "NOT_LOGGED"
    assert client.get("/api/receipt/does-not-exist").status_code == 404


async def test_r12_escalated_english_receipt_for_farmer_042(tmp_path: Path) -> None:
    dm, _ = _dialog(tmp_path)
    dm._farmer_seq = 41  # next farmer is SYN-FARMER-042
    sid = dm.create_session(lang="en-IN", block=BLOCK_A).session_id
    await dm.process_turn(session_id=sid, transcript_raw=SCENARIO, stt_path="text", lang="en-IN")
    await dm.process_turn(session_id=sid, transcript_raw="No, affected area is 5 acres", stt_path="text", lang="en-IN")
    done = await dm.process_turn(session_id=sid, transcript_raw="Yes, correct", stt_path="text", lang="en-IN")
    assert done.state == "LOGGED"
    sess = dm.sessions[sid]
    assert sess.report.farmerRef == "SYN-FARMER-042"
    sess.report.escalation = EscalationDecision(escalate=True, level="escalate", flagged=True)

    rc = dm.build_receipt(sess)
    assert rc.caseNo == "KL-042"
    assert rc.escalated is True
    assert rc.lang == "en-IN"
    assert rc.text.startswith("Case #KL-042 · rice · 5 acre · Escalated")
    assert check_outgoing_text(rc.text, lang="en-IN")[1] is False  # guardrail does not block it
    assert sess.replies[rc.replyId] == (rc.text, "en-IN")  # /api/tts can find it


def test_r12_logged_receipt_over_http_and_tts_lookup(tmp_path: Path) -> None:
    client = _client(tmp_path)
    sid = _log_report(client, BLOCK_A)
    resp = client.get(f"/api/receipt/{sid}")
    assert resp.status_code == 200
    rc = resp.json()
    assert set(rc) == {"caseNo", "text", "replyId", "lang", "escalated"}
    assert rc["caseNo"] == "KL-001"
    assert rc["escalated"] is False
    assert rc["text"].startswith("Case #KL-001 · rice · 2 acre · Logged")
    tts = client.get("/api/tts", params={"replyId": rc["replyId"], "sessionId": sid})
    assert tts.status_code != 404  # reply found; 503 only because no TTS key is configured


def test_r12_hindi_receipt_is_hindi(tmp_path: Path) -> None:
    client = _client(tmp_path)
    sid = _log_report(client, BLOCK_A, lang="hi-IN")
    rc = client.get(f"/api/receipt/{sid}").json()
    assert rc["lang"].startswith("hi")
    assert rc["text"].startswith("केस #KL-001 · ")
    assert "Case #" not in rc["text"]


async def test_r12_receipt_text_with_pesticide_in_symptom_is_guarded(tmp_path: Path) -> None:
    dm, _ = _dialog(tmp_path)
    sid = dm.create_session(lang="en-IN").session_id
    await dm.process_turn(session_id=sid, transcript_raw=SCENARIO, stt_path="text", lang="en-IN")
    done = await dm.process_turn(session_id=sid, transcript_raw="Yes, correct", stt_path="text", lang="en-IN")
    assert done.state == "LOGGED"
    sess = dm.sessions[sid]
    # Bypass extraction sanitising on purpose: a stored report (old DB row, model output)
    # must still never leak a pesticide name or dose into the receipt.
    sess.report.symptom = FieldValue(
        value="yellow leaves, used imidacloprid 5 ml per acre",
        display="yellow leaves, used imidacloprid 5 ml per acre",
        missing=False,
    )
    rc = dm.build_receipt(sess)
    low = rc.text.lower()
    assert "imidacloprid" not in low
    assert "5 ml" not in low
    # Whole text is swapped for a fixed safe template (the deflection itself trips the blocklist
    # words "medicine"/"treatment", so compare with the template instead of re-checking it).
    assert rc.text in (get_deflection_reply("en-IN"), get_escalation_message("en-IN"))
    assert sess.replies[rc.replyId][0] == rc.text


async def test_r12_receipt_from_a_pesticide_turn_never_carries_the_name(tmp_path: Path) -> None:
    client = _client(tmp_path)
    sid = client.post("/api/session/reset", json={"lang": "en-IN"}).json()["sessionId"]
    text = SCENARIO.replace("yellow leaves", "yellow leaves, I sprayed imidacloprid 5 ml per acre")
    client.post("/api/turn-text", json={"sessionId": sid, "text": text, "lang": "en-IN"})
    client.post("/api/turn-text", json={"sessionId": sid, "text": "Yes, correct", "lang": "en-IN"})
    resp = client.get(f"/api/receipt/{sid}")
    assert resp.status_code in (200, 409)
    if resp.status_code == 200:
        assert "imidacloprid" not in resp.json()["text"].lower()
        assert "5 ml" not in resp.json()["text"].lower()


# ---------------------------------------------------------------------------
# R13 and /api/clusters wiring
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "block",
    ["Mumbai", "syn-block-a", "SYN-BLOCK-D", "SYN-BLOCK-AA", " SYN-BLOCK-A", "SYN-BLOCK-A\n", ""],
)
def test_r13_non_synthetic_block_is_422(tmp_path: Path, block: str) -> None:
    client = _client(tmp_path)
    resp = client.post("/api/session/reset", json={"block": block})
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize("block", ["SYN-BLOCK-A", "SYN-BLOCK-B", "SYN-BLOCK-C", None])
def test_r13_synthetic_blocks_and_none_are_accepted(tmp_path: Path, block: str | None) -> None:
    client = _client(tmp_path)
    body = {"block": block} if block else {}
    resp = client.post("/api/session/reset", json=body)
    assert resp.status_code == 200
    assert resp.json()["report"]["block"] == block


def test_clusters_endpoint_end_to_end(tmp_path: Path) -> None:
    client = _client(tmp_path)
    assert client.get("/api/clusters").json() == []
    _log_report(client, BLOCK_A)
    assert client.get("/api/clusters").json() == []  # one farmer is not a cluster
    _log_report(client, BLOCK_B)
    assert client.get("/api/clusters").json() == []  # other block
    _log_report(client, BLOCK_A)
    clusters = client.get("/api/clusters").json()
    assert len(clusters) == 1
    assert clusters[0]["block"] == BLOCK_A
    assert clusters[0]["symptomKey"] == "yellowing"
    assert len(clusters[0]["farmerRefs"]) == 2
    assert len(clusters[0]["reportIds"]) == 2
    assert set(clusters[0]) == {"clusterId", "block", "symptomKey", "farmerRefs", "reportIds", "firstAt", "lastAt"}


def test_clusters_endpoint_survives_a_saved_report_with_bad_created_at(tmp_path: Path) -> None:
    cfg = _settings(tmp_path)
    app = create_app(cfg)
    client = TestClient(app)
    store: ReportStore = app.state.store
    store.save_report(_rep(1, "SYN-FARMER-001", BLOCK_A, "yellow leaves", "yesterday-ish"))
    store.save_report(_rep(2, "SYN-FARMER-002", BLOCK_A, "yellow leaves", T0))
    resp = client.get("/api/clusters")
    assert resp.status_code == 200
    assert resp.json() == []


def test_block_survives_to_the_saved_report(tmp_path: Path) -> None:
    client = _client(tmp_path)
    _log_report(client, BLOCK_B)
    reports = client.get("/api/reports").json()
    assert [r["block"] for r in reports] == [BLOCK_B]


async def test_session_created_without_block_keeps_block_none_and_old_json_still_loads(tmp_path: Path) -> None:
    dm, store = _dialog(tmp_path)
    sid = dm.create_session(lang="en-IN").session_id
    await dm.process_turn(session_id=sid, transcript_raw=SCENARIO, stt_path="text", lang="en-IN")
    assert store.list_reports()[0].block is None
    legacy = FieldReport.model_validate(
        {
            "reportId": "r",
            "sessionId": "s",
            "farmerRef": "SYN-FARMER-009",
            "createdAt": "2026-12-01T00:00:00Z",
            "updatedAt": "2026-12-01T00:00:00Z",
        }
    )
    assert legacy.block is None
    assert legacy.crop.lowConfidence is False and legacy.crop.verifyReason is None


# ---------------------------------------------------------------------------
# Adversarial regressions (fail today; see work/adversarial-field-radar.md)
# ---------------------------------------------------------------------------


async def test_distinct_farmers_keep_distinct_refs_after_a_server_restart(tmp_path: Path) -> None:
    """BLOCKER B2: the farmer counter restarts at 001 while the SQLite file persists, so two
    different people share one farmerRef and R4 ("needs 2 distinct farmers") hides their cluster."""
    cfg = _settings(tmp_path)
    for _ in range(2):  # two server lifetimes on the same database file
        store = ReportStore(cfg.SQLITE_PATH)
        dm = DialogManager(cfg, store, LlmGateway(cfg))
        sid = dm.create_session(lang="en-IN", block=BLOCK_A).session_id
        await dm.process_turn(session_id=sid, transcript_raw=SCENARIO, stt_path="text", lang="en-IN")
    refs = [r.farmerRef for r in ReportStore(cfg.SQLITE_PATH).list_reports()]
    assert len(refs) == 2
    assert len(set(refs)) == 2
