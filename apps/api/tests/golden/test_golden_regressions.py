"""Frozen golden regression tests for contracts/kisanlog-bugfixes.md."""

from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
import websockets
from botocore.exceptions import ClientError, MissingDependencyException, NoCredentialsError
from fastapi.testclient import TestClient

from app.config import Settings
from app.dialog import DialogManager
from app.escalation import build_escalation_decision, evaluate_rules
from app.extract import (
    detect_simple_intent,
    extract_turn_patch,
    make_field_value,
    regex_extract_fields,
)
from app.guardrail import check_outgoing_text, is_treatment_request, sanitize_symptom
from app.llm import LlmGateway, extract_json_dict
from app.main import create_app
from app.normalize import (
    extract_area,
    extract_duration,
    extract_sowing_date,
    normalize_transcript,
)
from app.schemas import AreaValue, DurationValue, FieldReport, FieldValue
from app.store import ReportStore
from app.templates import get_full_readback

REPO_ROOT = Path(__file__).resolve().parents[4]


def _empty_report() -> FieldReport:
    return FieldReport(
        reportId="rep-golden",
        sessionId="sess-golden",
        farmerRef="SYN-FARMER-001",
        createdAt="2026-12-12T00:00:00Z",
        updatedAt="2026-12-12T00:00:00Z",
    )


def _make_dialog(tmp_path: Path, *, demo_mode: bool = True) -> tuple[DialogManager, ReportStore]:
    cfg = Settings(
        SQLITE_PATH=tmp_path / "reports.db",
        FIXTURES_DIR=REPO_ROOT / "fixtures",
        DEMO_MODE=demo_mode,
        AWS_BEDROCK_ENABLED=False,
    )
    store = ReportStore(cfg.SQLITE_PATH)
    llm = LlmGateway(cfg)
    return DialogManager(cfg, store, llm), store


# ---------------------------------------------------------------------------
# Case #1 & Edge Cases #1, #2: Bedrock multi-model compatibility & fallbacks
# ---------------------------------------------------------------------------


async def test_golden_case1_kimi_k3_1_omits_temperature_and_bumps_reasoning_tokens() -> None:
    cfg = Settings(
        AWS_BEDROCK_ENABLED=True,
        AWS_BEDROCK_MODEL_ID="us.moonshotai.kimi-k3.1",
        DEMO_MODE=False,
    )
    gw = LlmGateway(cfg)
    gw._aws_session_checked = True

    recorded_calls: list[dict] = []

    class FakeBedrockClient:
        def __init__(self) -> None:
            self.attempt = 0

        def converse(self, **kwargs):
            self.attempt += 1
            recorded_calls.append(kwargs)
            if self.attempt == 1:
                return {
                    "stopReason": "max_tokens",
                    "output": {
                        "message": {
                            "content": [{"reasoningContent": {"reasoningText": {"text": "thinking..."}}}]
                        }
                    },
                }
            return {
                "stopReason": "end_turn",
                "output": {"message": {"content": [{"text": '{"crop": "rice"}'}]}},
            }

    gw._bedrock_client = FakeBedrockClient()
    result = await gw.complete_json(
        feature="extract",
        session_id="sess-k3",
        messages=[
            {"role": "system", "content": "Extract JSON."},
            {"role": "user", "content": "Dhan peela hai"},
        ],
        max_tokens=420,
    )
    assert result == {"crop": "rice"}
    assert len(recorded_calls) == 2
    assert "temperature" not in recorded_calls[0]["inferenceConfig"]
    assert recorded_calls[0]["inferenceConfig"]["maxTokens"] >= 1024
    assert "temperature" not in recorded_calls[1]["inferenceConfig"]
    assert recorded_calls[1]["inferenceConfig"]["maxTokens"] >= 1536


async def test_golden_case1_temperature_validation_retry_and_no_session_poisoning() -> None:
    cfg = Settings(
        AWS_BEDROCK_ENABLED=True,
        AWS_BEDROCK_MODEL_ID="moonshot.kimi-k2.5",
        DEMO_MODE=False,
    )
    gw = LlmGateway(cfg)
    gw._aws_session_checked = True

    seen_cfgs: list[dict] = []

    class TempRejectClient:
        def __init__(self) -> None:
            self.calls = 0

        def converse(self, **kwargs):
            self.calls += 1
            seen_cfgs.append(kwargs["inferenceConfig"])
            if self.calls == 1:
                raise ClientError(
                    {
                        "Error": {
                            "Code": "ValidationException",
                            "Message": "temperature is not supported by this model",
                        }
                    },
                    "Converse",
                )
            if self.calls == 2:
                return {
                    "stopReason": "end_turn",
                    "output": {"message": {"content": [{"text": "Let me explain: rice crop"}]}},
                }
            if self.calls == 3:
                return {
                    "stopReason": "end_turn",
                    "output": {"message": {"content": [{"text": '{"crop": "rice"}'}]}},
                }
            if self.calls == 4:
                raise ClientError(
                    {"Error": {"Code": "ValidationException", "Message": "malformed prompt"}},
                    "Converse",
                )
            raise TimeoutError("transient bedrock timeout")

    gw._bedrock_client = TempRejectClient()

    # Initial temperature rejection strips temperature and still repairs prose -> JSON
    res = await gw._call_bedrock(
        feature="extract",
        messages=[{"role": "user", "content": "Mera dhan hai"}],
        max_tokens=180,
        timeout_seconds=5.0,
    )
    assert res == {"crop": "rice"}
    assert "temperature" in seen_cfgs[0]
    assert "temperature" not in seen_cfgs[1]
    assert gw._aws_session_checked is True

    # Non-auth ValidationException must NOT poison _aws_session_checked
    res_val = await gw._call_bedrock(
        feature="extract",
        messages=[{"role": "user", "content": "test"}],
        max_tokens=180,
        timeout_seconds=5.0,
    )
    assert res_val is None
    assert gw._aws_session_checked is True

    # TimeoutError must NOT poison _aws_session_checked
    res_to = await gw._call_bedrock(
        feature="extract",
        messages=[{"role": "user", "content": "test"}],
        max_tokens=180,
        timeout_seconds=5.0,
    )
    assert res_to is None
    assert gw._aws_session_checked is True

    # Auth/credential failure DOES invalidate _aws_session_checked
    class AuthFailClient:
        def converse(self, **_kwargs):
            raise ClientError(
                {"Error": {"Code": "ExpiredTokenException", "Message": "token expired"}},
                "Converse",
            )

    gw._bedrock_client = AuthFailClient()
    res_auth = await gw._call_bedrock(
        feature="extract",
        messages=[{"role": "user", "content": "test"}],
        max_tokens=180,
        timeout_seconds=5.0,
    )
    assert res_auth is None
    assert gw._aws_session_checked is False


async def test_golden_edge_empty_choices_in_prune_and_evon_fall_back_to_bedrock() -> None:
    cfg = Settings(
        PRUNE_API_KEY="prune-test",
        PRUNE_MODEL="gemini-2.5-flash",
        GNANI_API_KEY="gnani-test",
        LLM_DIRECT_FALLBACK=True,
        AWS_BEDROCK_ENABLED=True,
        AWS_BEDROCK_MODEL_ID="us.amazon.nova-lite-v1:0",
        DEMO_MODE=False,
    )
    gw = LlmGateway(cfg)
    gw._aws_session_checked = True

    fake_parsed = MagicMock()
    fake_parsed.choices = []
    fake_raw = MagicMock()
    fake_raw.parse.return_value = fake_parsed
    fake_prune = MagicMock()
    fake_prune.chat.completions.with_raw_response.create = AsyncMock(return_value=fake_raw)
    gw._prune_client = fake_prune

    evon_req = httpx.Request("POST", cfg.GNANI_EVON_URL)
    evon_resp = httpx.Response(200, request=evon_req, json={"choices": []})
    fake_http = AsyncMock()
    fake_http.__aenter__.return_value = fake_http
    fake_http.__aexit__.return_value = None
    fake_http.post = AsyncMock(return_value=evon_resp)

    fake_bedrock = MagicMock()
    fake_bedrock.converse.return_value = {
        "stopReason": "end_turn",
        "output": {"message": {"content": [{"text": '{"escalate": false, "ruleIds": []}'}]}},
    }
    gw._bedrock_client = fake_bedrock

    with patch("app.llm.httpx.AsyncClient", return_value=fake_http):
        out = await gw.complete_json(
            feature="escalate",
            session_id="sess-empty-choices",
            messages=[{"role": "user", "content": "test"}],
            max_tokens=200,
        )

    assert out == {"escalate": False, "ruleIds": []}
    assert fake_bedrock.converse.call_count == 1


def test_golden_edge_extract_json_dict_handles_thinking_and_fences() -> None:
    raw_think = '<think>Maybe {"crop": "wheat"}</think>\n```json\n{"crop": "rice"}\n```'
    assert extract_json_dict(raw_think) == {"crop": "rice"}
    assert extract_json_dict('```json {"escalate": true}```') == {"escalate": True}
    assert extract_json_dict('```{"crop": "rice"}```') == {"crop": "rice"}
    assert extract_json_dict('Here is the JSON: {"escalate": true, "ruleIds": ["E1"]}') == {
        "escalate": True,
        "ruleIds": ["E1"],
    }


async def test_golden_edge_prune_json_decode_error_falls_back_to_bedrock() -> None:
    cfg = Settings(
        PRUNE_API_KEY="prune-test",
        PRUNE_MODEL="gemini-2.5-flash",
        GNANI_API_KEY="",
        LLM_DIRECT_FALLBACK=True,
        AWS_BEDROCK_ENABLED=True,
        AWS_BEDROCK_MODEL_ID="us.amazon.nova-lite-v1:0",
        DEMO_MODE=False,
    )
    gw = LlmGateway(cfg)
    gw._aws_session_checked = True

    fake_raw = MagicMock()
    fake_raw.parse.side_effect = json.JSONDecodeError("bad gateway html", "<html>", 0)
    fake_prune = MagicMock()
    fake_prune.chat.completions.with_raw_response.create = AsyncMock(return_value=fake_raw)
    gw._prune_client = fake_prune

    fake_bedrock = MagicMock()
    fake_bedrock.converse.return_value = {
        "stopReason": "end_turn",
        "output": {"message": {"content": [{"text": '{"crop": "rice"}'}]}},
    }
    gw._bedrock_client = fake_bedrock

    out = await gw.complete_json(
        feature="extract",
        session_id="sess-prune-bad-json",
        messages=[{"role": "user", "content": "dhan"}],
        max_tokens=200,
    )
    assert out == {"crop": "rice"}
    assert fake_bedrock.converse.call_count == 1


async def test_golden_edge_login_credential_error_and_session_ttl_recheck() -> None:
    cfg = Settings(
        AWS_BEDROCK_ENABLED=True,
        AWS_BEDROCK_MODEL_ID="us.amazon.nova-lite-v1:0",
        DEMO_MODE=False,
    )
    gw = LlmGateway(cfg)
    sts_mock = MagicMock()
    sts_mock.get_caller_identity.side_effect = [{"Account": "123"}, {"Account": "123"}]

    with patch("app.llm.boto3.client", return_value=sts_mock):
        assert gw.check_aws_session_sync() is True
        assert gw.check_aws_session_sync() is True
        assert sts_mock.get_caller_identity.call_count == 1

        # After 300s valid TTL expires, check_aws_session_sync rechecks STS
        gw._aws_session_checked_at = time.monotonic() - 305.0
        assert gw.check_aws_session_sync() is True
        assert sts_mock.get_caller_identity.call_count == 2

    class LoginRefreshRequired(Exception):
        pass

    class LoginFailBedrock:
        def converse(self, **_kwargs):
            raise LoginRefreshRequired("aws login session refresh required")

    gw._bedrock_client = LoginFailBedrock()
    res = await gw._call_bedrock(
        feature="extract",
        messages=[{"role": "user", "content": "dhan"}],
        max_tokens=180,
        timeout_seconds=5.0,
    )
    assert res is None
    assert gw._aws_session_checked is False


# ---------------------------------------------------------------------------
# Case #2: botocore[crt], check_aws_session_sync recovery, non-blocking /api/health
# ---------------------------------------------------------------------------


async def test_golden_case2_pyproject_crt_and_health_session_recovery(tmp_path: Path) -> None:
    pyproject_text = (REPO_ROOT / "apps" / "api" / "pyproject.toml").read_text(encoding="utf-8")
    assert "botocore[crt]" in pyproject_text

    cfg = Settings(
        SQLITE_PATH=tmp_path / "reports.db",
        FIXTURES_DIR=tmp_path / "fixtures",
        WEB_DIR=REPO_ROOT / "apps" / "web",
        DEMO_MODE=False,
        AWS_BEDROCK_ENABLED=True,
    )
    app = create_app(cfg)

    def slow_sts_fail():
        time.sleep(0.05)
        raise MissingDependencyException(msg="missing awscrt")

    sts_mock = MagicMock()
    sts_mock.get_caller_identity.side_effect = [
        NoCredentialsError(),
        {"Account": "123456789012"},
    ]

    with patch("app.llm.boto3.client", return_value=sts_mock):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            r1 = await client.get("/api/health")
            assert r1.status_code == 200
            assert r1.json()["awsSessionValid"] is False

            # Within TTL, cached False is returned without re-calling STS
            r2 = await client.get("/api/health")
            assert r2.json()["awsSessionValid"] is False
            assert sts_mock.get_caller_identity.call_count == 1

            # After recheck interval elapses, STS recovers cleanly to True
            app.state.llm._aws_session_checked_at = time.monotonic() - 20.0
            r3 = await client.get("/api/health")
            assert r3.json()["awsSessionValid"] is True
            assert sts_mock.get_caller_identity.call_count == 2

    # Verify check_aws_session does not block the asyncio event loop
    gw = LlmGateway(cfg)
    sts_blocking = MagicMock()
    sts_blocking.get_caller_identity.side_effect = slow_sts_fail
    with patch("app.llm.boto3.client", return_value=sts_blocking):
        ticks = 0

        async def ticker() -> None:
            nonlocal ticks
            for _ in range(3):
                await asyncio.sleep(0.01)
                ticks += 1

        res_ok, _ = await asyncio.gather(gw.check_aws_session(), ticker())
        assert res_ok is False
        assert ticks == 3


# ---------------------------------------------------------------------------
# Case #3: Symptom sanitization safe against blocklist in read-back
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw_symptom", "lang", "forbidden_tokens"),
    [
        (
            "Imidacloprid ke baad patte peele",
            "hi-IN",
            ["imidacloprid", "dawa", "dawai", "दवा"],
        ),
        (
            "क्लोरपायरीफॉस 20 ml per pump छिड़काव के बाद पत्ते पीले",
            "hi-IN",
            ["क्लोरपायरीफॉस", "ml per", "छिड़काव", "dawa", "दवा"],
        ),
        (
            "After spraying Bavistin 2 gm per litre leaves turned yellow",
            "en-IN",
            ["bavistin", "spraying", "gm per", "dawa"],
        ),
    ],
)
def test_golden_case3_sanitize_symptom_and_readback_pass_outgoing_guardrail(
    raw_symptom: str,
    lang: str,
    forbidden_tokens: list[str],
) -> None:
    sanitized, was_blocked = sanitize_symptom(raw_symptom, lang=lang)
    assert was_blocked is True
    for tok in forbidden_tokens:
        assert tok not in sanitized.lower()

    rep = _empty_report()
    rep.crop = make_field_value("crop", "rice", "dhan", "t1", lang=lang)
    rep.symptom = make_field_value("symptom", raw_symptom, raw_symptom, "t1", lang=lang)
    readback = get_full_readback(rep, lang=lang)
    safe_out, blocked_out, rule = check_outgoing_text(readback, lang=lang)
    assert blocked_out is False, f"Readback unexpectedly blocked by {rule}: {readback}"
    assert safe_out == readback


def test_golden_edge_specific_pesticide_treatment_request() -> None:
    assert is_treatment_request("Imidacloprid 20 ml per pump daal do kya?") is True
    assert is_treatment_request("Bavistin spray karein kya?") is True
    assert is_treatment_request("Imidacloprid ke baad patte peele") is False


# ---------------------------------------------------------------------------
# Case #4: Confirm-prefixed utterances with field data must NOT prematurely confirm
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("utterance", "expected_intent"),
    [
        ("Haan, dhan hai", None),
        ("Haan, 2 acre", None),
        ("Haan poore khet mein", None),
        ("Yes, rice crop", None),
        ("Haan, sahi hai", "confirm"),
        ("haanji", "confirm"),
        ("Okay correct", "confirm"),
    ],
)
def test_golden_case4_detect_simple_intent_confirm_boundaries(
    utterance: str,
    expected_intent: str | None,
) -> None:
    assert detect_simple_intent(normalize_transcript(utterance)) == expected_intent


async def test_golden_case4_collecting_confirm_prefixed_answers_extract_fields(tmp_path: Path) -> None:
    dialog, _ = _make_dialog(tmp_path, demo_mode=True)

    v1 = await dialog.process_turn(
        session_id=None,
        transcript_raw="Patte peele pad rahe hain",
        stt_path="stream",
        lang="hi-IN",
    )
    assert v1.state == "COLLECTING"
    assert v1.lastAskedField == "crop"

    v2 = await dialog.process_turn(
        session_id=v1.sessionId,
        transcript_raw="Haan, dhan hai",
        stt_path="stream",
        lang="hi-IN",
    )
    assert v2.state == "COLLECTING"
    assert v2.report.crop.value == "rice"
    assert v2.report.status != "logged"

    v3 = await dialog.process_turn(
        session_id=v1.sessionId,
        transcript_raw="Haan, 2 acre",
        stt_path="stream",
        lang="hi-IN",
    )
    assert v3.report.area_affected.value is not None
    assert v3.report.area_affected.value.amount == 2.0
    assert v3.report.area_affected.value.unit == "acre"
    assert v3.state != "LOGGED"

    # Whole-plot prefixed with Haan must escalate instead of logging
    w1 = await dialog.process_turn(
        session_id=None,
        transcript_raw="Mere dhan mein patte peele hain",
        stt_path="stream",
        lang="hi-IN",
    )
    w2 = await dialog.process_turn(
        session_id=w1.sessionId,
        transcript_raw="Haan poore khet mein",
        stt_path="stream",
        lang="hi-IN",
    )
    assert w2.state == "ESCALATED"
    assert w2.report.escalation.escalate is True


# ---------------------------------------------------------------------------
# Case #5: Multi-turn explicit outbreak denial clears escalation & preserves E3
# ---------------------------------------------------------------------------


async def test_golden_case5_explicit_outbreak_denial_clears_escalation(tmp_path: Path) -> None:
    dialog, _ = _make_dialog(tmp_path, demo_mode=True)

    v1 = await dialog.process_turn(
        session_id=None,
        transcript_raw=(
            "Mere dhan ke poore khet mein patte peele pad gaye hain, "
            "pandrah November ko boya tha, ab tillering stage hai, teen hafte se."
        ),
        stt_path="stream",
        lang="hi-IN",
    )
    assert v1.state == "ESCALATED"
    assert v1.report.escalation.escalate is True
    assert v1.report.escalation.flagged is True

    v2 = await dialog.process_turn(
        session_id=v1.sessionId,
        transcript_raw="Nahi, poore khet mein nahi, sirf ek kone mein kuch patte peele hain.",
        stt_path="stream",
        lang="hi-IN",
    )
    assert v2.report.escalation.escalate is False
    assert v2.report.escalation.flagged is False
    assert v2.report.escalation.matchedRules == []
    assert v2.state == "CONFIRMING"
    assert v2.report.area_affected.value is not None
    assert v2.report.area_affected.value.share_of_plot is None


async def test_golden_case5_edge_locust_swarm_stays_escalated_on_narrow_scope(
    tmp_path: Path,
) -> None:
    dialog, _ = _make_dialog(tmp_path, demo_mode=True)

    v1 = await dialog.process_turn(
        session_id=None,
        transcript_raw="Mere dhan ke poore khet mein tiddi dal aa gaya hai.",
        stt_path="stream",
        lang="hi-IN",
    )
    assert v1.state == "ESCALATED"
    assert any(r.ruleId == "E3" for r in v1.report.escalation.matchedRules)

    v2 = await dialog.process_turn(
        session_id=v1.sessionId,
        transcript_raw="Nahi, poore khet mein nahi, sirf ek kone mein hai.",
        stt_path="stream",
        lang="hi-IN",
    )
    assert v2.report.escalation.escalate is True
    assert v2.state == "ESCALATED"
    assert any(r.ruleId == "E3" for r in v2.report.escalation.matchedRules)


async def test_golden_case5_edge_narrow_corner_without_explicit_nahi_clears_e1(
    tmp_path: Path,
) -> None:
    dialog, _ = _make_dialog(tmp_path, demo_mode=True)
    v1 = await dialog.process_turn(
        session_id=None,
        transcript_raw="Mere dhan ke poore khet mein patte peele pad gaye hain.",
        stt_path="stream",
        lang="hi-IN",
    )
    assert v1.report.escalation.escalate is True

    v2 = await dialog.process_turn(
        session_id=v1.sessionId,
        transcript_raw="Sirf ek kone mein kuch patte peele hain.",
        stt_path="stream",
        lang="hi-IN",
    )
    assert v2.report.escalation.escalate is False
    assert v2.state == "CONFIRMING"


# ---------------------------------------------------------------------------
# Case #6: Turn 1 treatment deflection + extraction + synced sess.state
# ---------------------------------------------------------------------------


async def test_golden_case6_turn1_treatment_question_extracts_and_syncs_state(
    tmp_path: Path,
) -> None:
    dialog, store = _make_dialog(tmp_path, demo_mode=True)

    v1 = await dialog.process_turn(
        session_id=None,
        transcript_raw="Mere dhan ke poore khet mein patte peele pad gaye, kaunsi dawa daalein?",
        stt_path="stream",
        lang="hi-IN",
    )
    assert v1.report.crop.value == "rice"
    assert v1.report.area_affected.value is not None
    assert v1.report.area_affected.value.share_of_plot == 1.0
    assert v1.report.symptom.missing is False
    assert v1.report.escalation.escalate is True
    assert v1.state == "ESCALATED"
    assert dialog.sessions[v1.sessionId].state == "ESCALATED"
    assert "dawa" not in v1.reply.text.lower()

    v2 = await dialog.process_turn(
        session_id=v1.sessionId,
        transcript_raw="Haan, sahi hai",
        stt_path="stream",
        lang="hi-IN",
    )
    assert v2.state == "LOGGED"
    assert dialog.sessions[v1.sessionId].state == "LOGGED"
    assert v2.report.status == "logged"
    assert v2.report.escalation.flagged is True
    saved = store.list_reports()
    assert len(saved) == 1
    assert saved[0].status == "logged"


# ---------------------------------------------------------------------------
# Case #7: Half-field scope phrases, 60% khet, and aadha acre distinction
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "utterance",
    [
        "Aadha khet peela hai",
        "aadhe khet mein patte peele hain",
        "आधा खेत में पत्ते पीले हैं",
        "आधे खेत में पत्ते पीले हैं",
        "Half the field is yellow",
        "Half of the field is yellow",
    ],
)
def test_golden_case7_half_field_phrases_extract_fraction_and_e11(utterance: str) -> None:
    norm = normalize_transcript(utterance)
    area, _ = extract_area(norm)
    assert area is not None
    assert area.unit == "fraction"
    assert area.share_of_plot == 0.5

    rep = _empty_report()
    rep.area_affected = FieldValue(value=area, raw=utterance, missing=False)
    _esc, _lvl, rules = evaluate_rules(norm, rep)
    assert any(r.ruleId == "E11" for r in rules)
    dec = build_escalation_decision(full_text=norm, report=rep, lang="hi-IN")
    assert dec.escalate is True


def test_golden_case7_sixty_percent_khet_vs_aadha_acre() -> None:
    norm_pct = normalize_transcript("60% khet mein patte peele hain")
    area_pct, _ = extract_area(norm_pct)
    assert area_pct is not None
    assert area_pct.unit == "percent"
    assert area_pct.amount == 60.0
    assert area_pct.share_of_plot == 0.6

    rep_pct = _empty_report()
    rep_pct.area_affected = FieldValue(value=area_pct, raw="60%", missing=False)
    dec_pct = build_escalation_decision(full_text=norm_pct, report=rep_pct, lang="hi-IN")
    assert dec_pct.escalate is True

    norm_acre = normalize_transcript("aadha acre mein patte peele hain")
    assert "0.5 acre" in norm_acre
    area_acre, _ = extract_area(norm_acre)
    assert area_acre is not None
    assert area_acre.unit == "acre"
    assert area_acre.amount == 0.5
    assert area_acre.share_of_plot is None

    rep_acre = _empty_report()
    rep_acre.area_affected = FieldValue(value=area_acre, raw="0.5 acre", missing=False)
    dec_acre = build_escalation_decision(full_text=norm_acre, report=rep_acre, lang="hi-IN")
    assert dec_acre.escalate is False


# ---------------------------------------------------------------------------
# Case #8 & Edge Case #3: Numbers, decimals, relative/invalid dates, duration order
# ---------------------------------------------------------------------------


def test_golden_case8_normalizer_decimals_dates_and_duration_order() -> None:
    assert normalize_transcript("twenty five acre") == "25 acre"
    assert normalize_transcript("twenty-five acre") == "25 acre"

    fields = regex_extract_fields(normalize_transcript("2.5 acre mein patte peele"))
    assert "area_affected" in fields
    assert fields["area_affected"][0] == AreaValue(amount=2.5, unit="acre")
    assert "symptom" in fields
    assert "2.5 acre mein patte peele" in fields["symptom"][0]

    sowing_rel, _ = extract_sowing_date(
        normalize_transcript("do mahine pehle boya tha"),
        today=date(2026, 12, 12),
    )
    assert sowing_rel is not None
    assert sowing_rel.precision == "relative"
    assert sowing_rel.iso == "2026-10-13"

    assert extract_sowing_date(normalize_transcript("31 February"), today=date(2026, 12, 12)) == (
        None,
        None,
    )
    assert extract_sowing_date(normalize_transcript("30 February"), today=date(2026, 12, 12)) == (
        None,
        None,
    )

    dur, _ = extract_duration(
        normalize_transcript("boya tha 2 mahine pehle, patte peele 3 hafte se")
    )
    assert dur == DurationValue(amount=3.0, unit="week", approx=False)


async def test_golden_edge_correction_mode_ignores_unchanged_llm_fields(tmp_path: Path) -> None:
    cfg = Settings(
        SQLITE_PATH=tmp_path / "reports.db",
        DEMO_MODE=False,
        AWS_BEDROCK_ENABLED=False,
    )
    gw = LlmGateway(cfg)
    gw.complete_json = AsyncMock(  # type: ignore[method-assign]
        return_value={
            "intent": "correct",
            "crop": {"changed": False, "value": "wheat", "raw": "wheat"},
            "symptom": {"changed": False, "value": "blight", "raw": "blight"},
            "area_affected": {"changed": True, "value": "5 acre", "raw": "5 acre"},
        }
    )

    rep = _empty_report()
    rep.crop = make_field_value("crop", "rice", "dhan", "t1")
    patch_res = await extract_turn_patch(
        llm=gw,
        session_id="sess-corr",
        report=rep,
        transcript_raw="Nahi, paanch acre",
        mode="correct",
        last_asked_field=None,
        lang="hi-IN",
    )
    assert "area_affected" in patch_res.changes
    assert patch_res.changes["area_affected"].value == AreaValue(amount=5.0, unit="acre")
    assert "crop" not in patch_res.changes
    assert "symptom" not in patch_res.changes


@pytest.mark.parametrize(
    "bad_date",
    ["2026-02-31", "31 February", "31st February", "February 31", "February 31st", "30 February"],
)
async def test_golden_edge_invalid_llm_sowing_date_rejected(
    tmp_path: Path,
    bad_date: str,
) -> None:
    cfg = Settings(
        SQLITE_PATH=tmp_path / "reports.db",
        DEMO_MODE=False,
        AWS_BEDROCK_ENABLED=False,
    )
    gw = LlmGateway(cfg)
    gw.complete_json = AsyncMock(  # type: ignore[method-assign]
        return_value={
            "intent": "add_info",
            "crop": {"changed": True, "value": "rice", "raw": "dhan"},
            "sowing_date": {"changed": True, "value": bad_date, "raw": bad_date},
        }
    )

    patch_res = await extract_turn_patch(
        llm=gw,
        session_id="sess-bad-date",
        report=_empty_report(),
        transcript_raw=f"Mera dhan {bad_date} ko boya tha",
        mode="extract",
        last_asked_field=None,
        lang="hi-IN",
    )
    assert "sowing_date" not in patch_res.changes


# ---------------------------------------------------------------------------
# Case #9: Mid-turn Gnani WS ConnectionClosed triggers REST fallback & resolved lang
# ---------------------------------------------------------------------------


def test_golden_case9_ws_midturn_connection_closed_runs_rest_fallback(tmp_path: Path) -> None:
    cfg = Settings(
        GNANI_API_KEY="test-key",
        SQLITE_PATH=tmp_path / "reports.db",
        FIXTURES_DIR=tmp_path / "fixtures",
        WEB_DIR=REPO_ROOT / "apps" / "web",
        DEMO_MODE=False,
        AWS_BEDROCK_ENABLED=False,
    )
    app = create_app(cfg)
    client = TestClient(app)

    class DyingGnaniWs:
        def __init__(self) -> None:
            self.sent_count = 0

        def __aiter__(self):
            return self

        async def __anext__(self):
            await asyncio.sleep(0.05)
            raise websockets.exceptions.ConnectionClosedError(None, None)

        async def send(self, _item) -> None:
            self.sent_count += 1
            if self.sent_count >= 2:
                raise websockets.exceptions.ConnectionClosedError(None, None)

        async def close(self) -> None:
            return None

    with (
        patch("app.stt_proxy.websockets.connect", new=AsyncMock(return_value=DyingGnaniWs())),
        patch(
            "app.stt_proxy.transcribe_clip_rest",
            new=AsyncMock(return_value=("Mere dhan mein 2 acre peele patte hain.", "hi-IN")),
        ) as rest_mock,
        patch("app.llm.LlmGateway.complete_json", new=AsyncMock(return_value=None)),
        patch("app.llm.LlmGateway.bedrock_escalation_opinion", new=AsyncMock(return_value=None)),
    ):
        with client.websocket_connect("/ws/stt?lang=hi-IN,en-IN") as ws:
            ready = json.loads(ws.receive_text())
            assert ready["type"] == "ready"
            _init_state = json.loads(ws.receive_text())

            ws.send_bytes(b"\x01\x02" * 1250)
            ws.send_text(json.dumps({"type": "end_turn"}))

            final_msg = json.loads(ws.receive_text())
            state_msg = json.loads(ws.receive_text())

    assert rest_mock.await_count == 1
    assert final_msg["type"] == "turn_final"
    assert final_msg["sttPath"] == "rest"
    assert final_msg["detectedLanguage"] == "hi-IN"
    assert state_msg["session"]["report"]["crop"]["value"] == "rice"
    assert state_msg["session"]["report"]["area_affected"]["value"]["amount"] == 2.0
    assert state_msg["session"]["report"]["language"] == "hi-IN"


def test_golden_case9_edge_ws_partial_then_connection_closed_runs_rest_fallback(
    tmp_path: Path,
) -> None:
    cfg = Settings(
        GNANI_API_KEY="test-key",
        SQLITE_PATH=tmp_path / "reports.db",
        FIXTURES_DIR=tmp_path / "fixtures",
        WEB_DIR=REPO_ROOT / "apps" / "web",
        DEMO_MODE=False,
        AWS_BEDROCK_ENABLED=False,
    )
    app = create_app(cfg)
    client = TestClient(app)

    class PartialThenDieWs:
        def __init__(self) -> None:
            self._sent_partial = False

        def __aiter__(self):
            return self

        async def __anext__(self):
            if not self._sent_partial:
                self._sent_partial = True
                return json.dumps(
                    {
                        "type": "transcript",
                        "text": "Mere dhan",
                        "segment_id": "seg-1",
                        "detected_language_code": "hi-IN",
                    }
                )
            await asyncio.sleep(0.05)
            raise websockets.exceptions.ConnectionClosedError(None, None)

        async def send(self, item) -> None:
            if isinstance(item, str):
                raise websockets.exceptions.ConnectionClosedError(None, None)

        async def close(self) -> None:
            return None

    with (
        patch("app.stt_proxy.websockets.connect", new=AsyncMock(return_value=PartialThenDieWs())),
        patch(
            "app.stt_proxy.transcribe_clip_rest",
            new=AsyncMock(return_value=("Mere dhan ke poore khet mein patte peele hain.", "hi-IN")),
        ) as rest_mock,
        patch("app.llm.LlmGateway.complete_json", new=AsyncMock(return_value=None)),
        patch("app.llm.LlmGateway.bedrock_escalation_opinion", new=AsyncMock(return_value=None)),
    ):
        with client.websocket_connect("/ws/stt?lang=hi-IN,en-IN") as ws:
            ready = json.loads(ws.receive_text())
            assert ready["type"] == "ready"
            _init_state = json.loads(ws.receive_text())

            ws.send_bytes(b"\x01\x02" * 1250)
            ws.send_text(json.dumps({"type": "end_turn"}))

            partial_msg = json.loads(ws.receive_text())
            final_msg = json.loads(ws.receive_text())
            state_msg = json.loads(ws.receive_text())

    assert partial_msg["type"] == "partial"
    assert rest_mock.await_count == 1
    assert final_msg["type"] == "turn_final"
    assert final_msg["sttPath"] == "rest"
    assert final_msg["text"] == "Mere dhan ke poore khet mein patte peele hain."
    assert state_msg["session"]["report"]["escalation"]["escalate"] is True


# ---------------------------------------------------------------------------
# Case #10 & Edge Case #4: Frontend session reconnect, pointer capture & SW cache
# ---------------------------------------------------------------------------


def test_golden_case10_frontend_reconnect_pointer_guard_and_sw_cache() -> None:
    app_js = (REPO_ROOT / "apps" / "web" / "app.js").read_text(encoding="utf-8")
    sw_js = (REPO_ROOT / "apps" / "web" / "sw.js").read_text(encoding="utf-8")

    # startNewReport must force-reconnect the WebSocket with the new sessionId
    start_new_block = re.search(
        r"async function startNewReport\(\)\s*\{.*?\n  \}",
        app_js,
        flags=re.DOTALL,
    )
    assert start_new_block is not None
    assert "connectSttSocket(true)" in start_new_block.group(0)

    # connectSttSocket(forceReconnect) must close previous WS and guard stale socket handlers
    assert "function connectSttSocket(forceReconnect = false)" in app_js
    assert "ws.close()" in app_js
    assert "if (socket !== ws) return;" in app_js
    assert "if (socket === ws) {" in app_js

    # Pointer capture and async getUserMedia / addModule abort + sequence guards
    assert "setPointerCapture(e.pointerId)" in app_js
    assert "MIN_RECORD_MS = 400" in app_js
    assert "const mySeq = ++recordingSeq;" in app_js
    assert "const stream = await navigator.mediaDevices.getUserMedia" in app_js
    assert app_js.count("if (!isRecording || mySeq !== recordingSeq)") >= 2

    # Service worker must use bumped cache version and network-first strategy for assets
    cache_match = re.search(r'const CACHE_NAME = "([^"]+)"', sw_js)
    assert cache_match is not None
    assert cache_match.group(1) != "kisanlog-shell-v1"
    assert 'url.pathname.startsWith("/api/")' in sw_js
    assert "caches.delete" in sw_js
    assert "fetch(event.request)" in sw_js


def test_golden_case10_chat_ui_contract_csp_and_xss_safety() -> None:
    web_dir = REPO_ROOT / "apps" / "web"
    index_html = (web_dir / "index.html").read_text(encoding="utf-8")
    styles_css = (web_dir / "styles.css").read_text(encoding="utf-8")
    app_js = (web_dir / "app.js").read_text(encoding="utf-8")

    # Required chat-first DOM elements
    for element_id in (
        'id="chat-messages"',
        'id="btn-repeat"',
        'id="ledger-toggle-btn"',
        'id="fields-grid"',
        'id="send-text-btn"',
    ):
        assert element_id in index_html

    # CSP compliance: external scripts only, zero inline event handlers
    script_tags = re.findall(r"<script\b([^>]*)>(.*?)</script>", index_html, flags=re.I | re.S)
    assert len(script_tags) == 1
    assert 'src="/app.js"' in script_tags[0][0]
    assert script_tags[0][1].strip() == ""
    assert re.search(r"\son[a-z]+\s*=", index_html, flags=re.I) is None

    # Chat turn guards, duplicate greeting suppression, and XSS-safe DOM rendering
    assert "suppressInitialGreeting" in app_js
    assert "isSendingTurn" in app_js
    assert "renderedReplyIds" in app_js
    assert "appendFarmerMessage" in app_js
    assert "appendAssistantMessage" in app_js
    assert ".textContent =" in app_js

    inner_html_rhs = re.findall(r"\.innerHTML\s*=\s*([^\n;]+)", app_js)
    assert inner_html_rhs, "Expected explicit container clears via innerHTML = ''"
    assert all(rhs.strip() in {'""', "''"} for rhs in inner_html_rhs)
    for unsafe_sink in ("insertAdjacentHTML", "outerHTML", "document.write", "eval("):
        assert unsafe_sink not in app_js

    # Responsive chat & ledger layout rules + reduced motion
    assert ".chat-messages" in styles_css
    assert ".composer-dock" in styles_css
    assert "@media (min-width: 860px)" in styles_css
    assert "@media (prefers-reduced-motion: reduce)" in styles_css


# ---------------------------------------------------------------------------
# Guardrail past-tense vs questions, LLM escalation invariance, Field Notebook UI
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("utterance", "expected"),
    [
        ("Mere dhan mein imidacloprid daala tha, patte peele hain", False),
        ("Mere dhan mein imidacloprid daala tha aur patte peele hain", False),
        ("मैंने धान में इमिडाक्लोप्रिड डाला था, पत्ते पीले हैं", False),
        ("Bavistin chhidka tha, ab patte sookh rahe hain", False),
        ("I used chlorpyrifos yesterday, leaves are yellowing", False),
        ("Mere dhan mein dawa daali thi, patte peele hain", False),
        ("Imidacloprid daala tha, ab patte peele kyon ho rahe hain?", False),
        ("Imidacloprid daala tha, ab kaunsi dawa daalein?", True),
        ("Imidacloprid daala tha, ab kya karein?", True),
        ("Imidacloprid daala tha, kitna daalein?", True),
        ("Imidacloprid daala tha, kitna ml daalein?", True),
        ("Imidacloprid daala tha, ab kaunsa spray chahiye", True),
        ("Confidor chhidka tha, ab dawai chahiye", True),
        ("Imidacloprid daala tha, ab kya chhidkav karein", True),
        ("Confidor 2 ml per litre lagayein", True),
        ("dawa batao", True),
        ("pesticide lagayein kya", True),
    ],
)
def test_golden_guardrail_past_tense_pesticide_vs_questions(
    utterance: str,
    expected: bool,
) -> None:
    assert is_treatment_request(utterance) is expected


async def test_golden_guardrail_past_tense_pesticide_logs_cleanly_in_dialog(
    tmp_path: Path,
) -> None:
    dialog, _ = _make_dialog(tmp_path, demo_mode=True)

    v1 = await dialog.process_turn(
        session_id=None,
        transcript_raw=(
            "Mere dhan mein imidacloprid daala tha aur patte peele hain, 2 acre mein, 3 hafte se."
        ),
        stt_path="stream",
        lang="hi-IN",
    )
    assert v1.state == "COLLECTING"
    assert v1.report.crop.value == "rice"
    assert v1.report.area_affected.value is not None
    assert v1.report.area_affected.value.amount == 2.0
    assert v1.report.symptom.value is not None
    assert "imidacloprid" not in v1.report.symptom.value.lower()
    assert v1.reply.guardrailBlocked is False

    v2 = await dialog.process_turn(
        session_id=v1.sessionId,
        transcript_raw="tillering stage hai, 15 November ko boya tha",
        stt_path="stream",
        lang="hi-IN",
    )
    assert v2.state == "CONFIRMING"
    assert v2.reply.guardrailBlocked is False
    assert "imidacloprid" not in v2.reply.text.lower()
    assert "dawa" not in v2.reply.text.lower()


async def test_golden_llm_cannot_hallucinate_denies_outbreak_sign(tmp_path: Path) -> None:
    cfg = Settings(
        SQLITE_PATH=tmp_path / "reports.db",
        DEMO_MODE=False,
        AWS_BEDROCK_ENABLED=False,
    )
    gw = LlmGateway(cfg)
    gw.complete_json = AsyncMock(  # type: ignore[method-assign]
        return_value={
            "intent": "correct",
            "deniesOutbreakSign": True,
            "area_affected": {"changed": True, "value": "5 acre", "raw": "5 acre"},
        }
    )
    gw.bedrock_escalation_opinion = AsyncMock(return_value=None)  # type: ignore[method-assign]

    dialog = DialogManager(cfg, ReportStore(cfg.SQLITE_PATH), gw)

    t1 = await dialog.process_turn(
        session_id=None,
        transcript_raw="Mere dhan ke poore khet mein patte peele pad gaye hain.",
        stt_path="stream",
        lang="hi-IN",
    )
    assert t1.state == "ESCALATED"
    assert t1.report.escalation.escalate is True

    t2 = await dialog.process_turn(
        session_id=t1.sessionId,
        transcript_raw="Nahi, paanch acre",
        stt_path="stream",
        lang="hi-IN",
    )
    assert t2.state == "ESCALATED"
    assert t2.report.escalation.escalate is True
    assert t2.report.escalation.flagged is True
    assert t2.report.area_affected.value is not None
    assert t2.report.area_affected.value.amount == 5.0


def test_golden_case10_field_notebook_theme_and_ws_resilience_guards() -> None:
    web_dir = REPO_ROOT / "apps" / "web"
    index_html = (web_dir / "index.html").read_text(encoding="utf-8")
    styles_css = (web_dir / "styles.css").read_text(encoding="utf-8")
    app_js = (web_dir / "app.js").read_text(encoding="utf-8")
    manifest = (web_dir / "manifest.webmanifest").read_text(encoding="utf-8")
    sw_js = (web_dir / "sw.js").read_text(encoding="utf-8")

    # Opening-frame REST safety, stale epoch guard, mobile audio decode fallback, waveform & diff
    for token in (
        "turnMissedWsFrames",
        "sessionEpoch",
        "playAudioBufferFallback",
        "activeBufferSource",
        "sharedAudioCtx",
        "createAnalyser",
        "prevFieldValues",
        "prefers-reduced-motion",
    ):
        assert token in app_js

    # Field Notebook light palette & circular PTT dock & landing hero
    assert "#FAF7F0" in styles_css
    assert "#14452F" in styles_css
    assert "#C85A17" in styles_css
    assert "width: 76px;" in styles_css
    assert "height: 76px;" in styles_css
    assert 'id="landing-hero"' in index_html
    assert 'id="btn-start-voice-log"' in index_html
    assert 'id="btn-save-log"' in index_html
    assert 'id="btn-alert-officer"' in index_html
    assert "#FAF7F0" in manifest
    sw_cache = re.search(r'const CACHE_NAME = "kisanlog-shell-v(\d+)"', sw_js)
    assert sw_cache is not None
    assert int(sw_cache.group(1)) >= 8

    # Zero emojis & zero external font/CDN URLs across web shell
    emoji_re = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
    for content in (index_html, styles_css, app_js, manifest, sw_js):
        assert emoji_re.findall(content) == []
    assert re.findall(r"https?://[^\s\"')]+", index_html) == []
    assert re.findall(r"https?://[^\s\"')]+", styles_css) == []
    app_urls = re.findall(r"https?://[^\s\"')]+", app_js)
    assert all(u == "http://www.w3.org/2000/svg" for u in app_urls)


# ---------------------------------------------------------------------------
# Case #13/#14: LLM fields must be grounded in the transcript (2026-12-12 call turn)
# ---------------------------------------------------------------------------


async def test_golden_case13_question_only_transcript_yields_no_llm_fields(tmp_path: Path) -> None:
    cfg = Settings(SQLITE_PATH=tmp_path / "reports.db", DEMO_MODE=False, AWS_BEDROCK_ENABLED=False)
    gw = LlmGateway(cfg)
    gw.complete_json = AsyncMock(  # type: ignore[method-assign]
        return_value={
            "intent": "add_info",
            "crop": {"changed": True, "value": "wheat", "raw": "wheat"},
            "symptom": {"changed": True, "value": "yellowing leaves", "raw": "yellowing leaves"},
            "area_affected": {"changed": True, "value": "2 acre", "raw": "2 acre"},
        }
    )
    patch_res = await extract_turn_patch(
        llm=gw,
        session_id="sess-question-only",
        report=_empty_report(),
        transcript_raw="नमस्ते, अपनी फसल की समस्या बताएँ। कौन सी फसल है, लक्षण क्या हैं और कितने हिस्से में समस्या है?",
        mode="extract",
        last_asked_field=None,
        lang="hi-IN",
    )
    assert "crop" not in patch_res.changes
    assert "symptom" not in patch_res.changes
    assert "area_affected" not in patch_res.changes


async def test_golden_case14_devanagari_evidence_is_kept(tmp_path: Path) -> None:
    cfg = Settings(SQLITE_PATH=tmp_path / "reports.db", DEMO_MODE=False, AWS_BEDROCK_ENABLED=False)
    gw = LlmGateway(cfg)
    gw.complete_json = AsyncMock(  # type: ignore[method-assign]
        return_value={
            "intent": "add_info",
            "crop": {"changed": True, "value": "wheat", "raw": "गेहूं"},
            "symptom": {"changed": True, "value": "पत्ते पीले", "raw": "पत्ते पीले"},
        }
    )
    patch_res = await extract_turn_patch(
        llm=gw,
        session_id="sess-deva",
        report=_empty_report(),
        transcript_raw="मेरे गेहूं के पत्ते पीले हो रहे हैं",
        mode="extract",
        last_asked_field=None,
        lang="hi-IN",
    )
    assert "crop" in patch_res.changes
    assert "symptom" in patch_res.changes

# ---------------------------------------------------------------------------
# Cases #15-#19: grounding review findings (work/adversarial-grounding.md)
# ---------------------------------------------------------------------------


def _mock_gw(tmp_path: Path, payload: dict) -> LlmGateway:
    cfg = Settings(SQLITE_PATH=tmp_path / "reports.db", DEMO_MODE=False, AWS_BEDROCK_ENABLED=False)
    gw = LlmGateway(cfg)
    gw.complete_json = AsyncMock(return_value=payload)  # type: ignore[method-assign]
    return gw


@pytest.mark.parametrize(
    ("transcript", "raw"),
    [
        ("kitne acre mein samasya hai?", "2 acre"),
        ("कितने क्षेत्र में यह समस्या है — जैसे एकड़ या बीघा?", "2 एकड़"),
        ("How much area is affected, for example in acres or bigha?", "2 acres"),
    ],
)
async def test_golden_case15_unit_word_does_not_ground_invented_number(
    tmp_path: Path, transcript: str, raw: str
) -> None:
    gw = _mock_gw(
        tmp_path,
        {"intent": "add_info", "area_affected": {"changed": True, "value": raw, "raw": raw}},
    )
    patch_res = await extract_turn_patch(
        llm=gw, session_id="s15", report=_empty_report(), transcript_raw=transcript,
        mode="extract", last_asked_field=None, lang="hi-IN",
    )
    assert "area_affected" not in patch_res.changes


@pytest.mark.parametrize(
    "transcript",
    [
        "फसल खराब हो गई क्या करूं",
        "batata kharab ho gaya, kya karu",
        "maine kal bataya tha fasal kharab hai",
        "कबूतरों से फसल का नुकसान हो रहा है",
        "क्यारी में फसल खराब है",
    ],
)
def test_golden_case16_statements_with_ask_words_keep_symptom(transcript: str) -> None:
    hits = regex_extract_fields(normalize_transcript(transcript), lang="hi-IN")
    assert "symptom" in hits


async def test_golden_case17_invented_symptom_value_cannot_ride_on_stop_words(tmp_path: Path) -> None:
    gw = _mock_gw(
        tmp_path,
        {
            "intent": "add_info",
            "symptom": {"changed": True, "value": "locust swarm eating whole field", "raw": "meri fasal"},
        },
    )
    patch_res = await extract_turn_patch(
        llm=gw, session_id="s17a", report=_empty_report(), transcript_raw="meri fasal ka hal bataiye",
        mode="extract", last_asked_field=None, lang="hi-IN",
    )
    assert "symptom" not in patch_res.changes

    gw2 = _mock_gw(
        tmp_path,
        {"intent": "add_info", "symptom": {"changed": True, "value": "locust swarm", "raw": "patte murjha"}},
    )
    patch2 = await extract_turn_patch(
        llm=gw2, session_id="s17b", report=_empty_report(), transcript_raw="Mere khet mein patte murjha rahe",
        mode="extract", last_asked_field=None, lang="hi-IN",
    )
    assert "locust" not in str(patch2.changes["symptom"].value).lower()


async def test_golden_case18_unicode_variants_still_ground(tmp_path: Path) -> None:
    gw = _mock_gw(
        tmp_path,
        {"intent": "add_info", "crop": {"changed": True, "value": "green_gram", "raw": "मूंग"}},
    )
    patch_res = await extract_turn_patch(
        llm=gw, session_id="s18", report=_empty_report(), transcript_raw="मेरी मूँग की फ़सल में दिक्कत है",
        mode="extract", last_asked_field=None, lang="hi-IN",
    )
    assert "crop" in patch_res.changes


@pytest.mark.parametrize(
    "transcript",
    ["Which part of the whole field has a problem?", "kya yeh galat hai ya sahi samasya hai?"],
)
def test_golden_case19_cue_substrings_do_not_make_questions_symptoms(transcript: str) -> None:
    hits = regex_extract_fields(normalize_transcript(transcript), lang="hi-IN")
    assert "symptom" not in hits

async def test_golden_case20_llm_outbreak_vote_needs_quoted_evidence(tmp_path: Path) -> None:
    """Real 2026-12-12 run: the greeting question alone got an LLM E1 vote quoting
    'पूरी फसल में पीलापन', words the farmer never said."""
    cfg = Settings(SQLITE_PATH=tmp_path / "reports.db", DEMO_MODE=False, AWS_BEDROCK_ENABLED=False)
    gw = LlmGateway(cfg)

    async def fake(*, feature: str, **_kw: object) -> dict:
        if feature == "escalate":
            return {"escalate": True, "ruleIds": ["E1"], "evidence": "पूरी फसल में पीलापन", "confidence": 0.9}
        return {"intent": "add_info"}

    gw.complete_json = AsyncMock(side_effect=fake)  # type: ignore[method-assign]
    gw.bedrock_escalation_opinion = AsyncMock(return_value=None)  # type: ignore[method-assign]
    dialog = DialogManager(cfg, ReportStore(cfg.SQLITE_PATH), gw)
    view = await dialog.process_turn(
        session_id=None,
        transcript_raw="नमस्ते, अपनी फसल की समस्या बताएँ। कौन सी फसल है, लक्षण क्या हैं और कितने हिस्से में समस्या है?",
        stt_path="rest",
        lang="hi-IN",
    )
    assert view.report.escalation.escalate is False
    assert "llm" not in view.report.escalation.decidedBy

    async def fake_grounded(*, feature: str, **_kw: object) -> dict:
        if feature == "escalate":
            return {"escalate": True, "ruleIds": ["E1"], "evidence": "poore khet mein patte peele", "confidence": 0.9}
        return {"intent": "add_info"}

    gw.complete_json = AsyncMock(side_effect=fake_grounded)  # type: ignore[method-assign]
    view2 = await dialog.process_turn(
        session_id=None,
        transcript_raw="Mere dhan ke poore khet mein patte peele pad gaye hain.",
        stt_path="rest",
        lang="hi-IN",
    )
    assert view2.report.escalation.escalate is True

# ---------------------------------------------------------------------------
# Cases #21-#25: grounding re-review findings (work/adversarial-grounding-2.md)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "transcript",
    [
        "नमस्ते! अपनी फसल की समस्या बताएं — कौन सी फसल है, लक्षण क्या हैं, और कितने हिस्से में समस्या है?",
        "Hello! Describe your crop problem — which crop, what symptoms you see, and how much area is affected.",
        "यह समस्या कितने दिनों या हफ्तों से है",
        "Since when have you noticed this problem",
        "आपकी बताई समस्या प्रकोप के चेतावनी संकेत से मिलती है।",
        "फसल अभी किस अवस्था में है — जैसे पौध, कल्ले या फूल?",
        "आपकी फसल में क्या समस्या है",
    ],
)
async def test_golden_case21_bot_prompt_echo_fills_nothing(tmp_path: Path, transcript: str) -> None:
    gw = _mock_gw(tmp_path, {"intent": "add_info"})
    patch_res = await extract_turn_patch(
        llm=gw, session_id="s21", report=_empty_report(), transcript_raw=transcript,
        mode="extract", last_asked_field=None, lang="hi-IN",
    )
    assert patch_res.changes == {}


@pytest.mark.parametrize(
    "transcript",
    [
        "kitna nuksan ho gaya fasal ko",
        "meri fasal kharab ho gayi hai bataiye",
        "kitna bhi karo fasal kharab ho jaati hai",
        "maine kal bataya tha fasal kharab hai",
    ],
)
def test_golden_case22_damage_statements_with_ask_words_keep_symptom(transcript: str) -> None:
    hits = regex_extract_fields(normalize_transcript(transcript), lang="hi-IN")
    assert "symptom" in hits


@pytest.mark.parametrize(
    ("transcript", "field", "value", "raw"),
    [
        ("kitne acre mein samasya hai?", "area_affected", "2 acre", "acre"),
        ("kitne din se yeh ho raha hai?", "since_when", "5 days", "kitne din"),
    ],
)
async def test_golden_case23_invented_number_in_value_is_dropped(
    tmp_path: Path, transcript: str, field: str, value: str, raw: str
) -> None:
    gw = _mock_gw(tmp_path, {"intent": "add_info", field: {"changed": True, "value": value, "raw": raw}})
    patch_res = await extract_turn_patch(
        llm=gw, session_id="s23", report=_empty_report(), transcript_raw=transcript,
        mode="extract", last_asked_field=None, lang="hi-IN",
    )
    assert field not in patch_res.changes


async def test_golden_case24_llm_vote_needs_evidence_or_a_real_symptom(tmp_path: Path) -> None:
    cfg = Settings(SQLITE_PATH=tmp_path / "reports.db", DEMO_MODE=False, AWS_BEDROCK_ENABLED=False)
    gw = LlmGateway(cfg)
    gw.bedrock_escalation_opinion = AsyncMock(return_value=None)  # type: ignore[method-assign]

    async def no_quote(*, feature: str, **_kw: object) -> dict:
        if feature == "escalate":
            return {"escalate": True, "ruleIds": ["E1"], "evidence": "", "confidence": 0.9}
        return {"intent": "add_info"}

    gw.complete_json = AsyncMock(side_effect=no_quote)  # type: ignore[method-assign]
    dialog = DialogManager(cfg, ReportStore(cfg.SQLITE_PATH), gw)
    v1 = await dialog.process_turn(
        session_id=None, transcript_raw="Aapki fasal ka haal kya hai?", stt_path="rest", lang="hi-IN"
    )
    assert v1.report.escalation.escalate is False

    async def translated_quote(*, feature: str, **_kw: object) -> dict:
        if feature == "escalate":
            return {"escalate": True, "ruleIds": ["E1"], "evidence": "all leaves burnt overnight", "confidence": 0.9}
        return {"intent": "add_info", "symptom": {"changed": True, "value": "patte jal gaye", "raw": "patte jal gaye"}}

    gw.complete_json = AsyncMock(side_effect=translated_quote)  # type: ignore[method-assign]
    v2 = await dialog.process_turn(
        session_id=None, transcript_raw="mere khet mein ek hi raat mein saare patte jal gaye",
        stt_path="rest", lang="hi-IN",
    )
    assert v2.report.escalation.escalate is True


@pytest.mark.parametrize(
    ("raw", "transcript"),
    [("2 acres", "2 acre mein patte peele"), ("15th November", "maine 15 November ko boya")],
)
def test_golden_case25_plural_and_ordinal_evidence_grounds(raw: str, transcript: str) -> None:
    from app.extract import is_grounded

    assert is_grounded(raw, transcript)

async def test_golden_case26_grounded_place_word_cannot_carry_invented_crop(tmp_path: Path) -> None:
    """Real 2026-12-12 run: no crop was said, the model returned wheat quoting 'khet'."""
    gw = _mock_gw(tmp_path, {"intent": "add_info", "crop": {"changed": True, "value": "wheat", "raw": "khet"}})
    patch_res = await extract_turn_patch(
        llm=gw, session_id="s26", report=_empty_report(),
        transcript_raw="mere khet mein patte peele ho rahe hain aur phail rahe hain",
        mode="extract", last_asked_field=None, lang="hi-IN",
    )
    assert "crop" not in patch_res.changes

# ---------------------------------------------------------------------------
# Cases #27-#31: grounding re-review round 3 (work/adversarial-grounding-3.md)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "answer",
    [
        "2 एकड़ में समस्या है",
        "यह समस्या 3 दिनों से है",
        "फसल अभी फूल की अवस्था में है",
        "यह धान की फसल की बात है",
        "the crop is in tillering stage",
        "the crop was sown yesterday",
        "फसल की बुवाई कल की गई थी",
        "मेरी फसल में समस्या है",
    ],
)
def test_golden_case27_short_answers_to_app_questions_are_not_echo(answer: str) -> None:
    from app.extract import strip_bot_echo

    assert strip_bot_echo(answer) == answer


async def test_golden_case28_escalation_ignores_the_apps_own_echo(tmp_path: Path) -> None:
    cfg = Settings(SQLITE_PATH=tmp_path / "reports.db", DEMO_MODE=False, AWS_BEDROCK_ENABLED=False)
    gw = LlmGateway(cfg)
    gw.bedrock_escalation_opinion = AsyncMock(return_value=None)  # type: ignore[method-assign]

    async def fake(*, feature: str, **_kw: object) -> dict:
        if feature == "escalate":
            return {"escalate": True, "ruleIds": ["E1"], "evidence": "समस्या बताएं", "confidence": 0.9}
        return {"intent": "other"}

    gw.complete_json = AsyncMock(side_effect=fake)  # type: ignore[method-assign]
    dialog = DialogManager(cfg, ReportStore(cfg.SQLITE_PATH), gw)
    view = await dialog.process_turn(
        session_id=None,
        transcript_raw="नमस्ते! अपनी फसल की समस्या बताएं — कौन सी फसल है, लक्षण क्या हैं, और कितने हिस्से में समस्या है?",
        stt_path="rest",
        lang="hi-IN",
    )
    assert view.report.escalation.escalate is False


@pytest.mark.parametrize(
    ("transcript", "value", "raw"),
    [
        ("ganne ki fasal sookh rahi hai", "sugarcane", "ganne"),
        ("चने की फसल पीली है", "chickpea", "चने"),
        ("मेरी मूँग की फसल में पत्ते पीले हैं", "green_gram", "मूँग"),
    ],
)
async def test_golden_case29_named_crop_in_variant_spelling_is_kept(
    tmp_path: Path, transcript: str, value: str, raw: str
) -> None:
    gw = _mock_gw(tmp_path, {"intent": "add_info", "crop": {"changed": True, "value": value, "raw": raw}})
    patch_res = await extract_turn_patch(
        llm=gw, session_id="s29", report=_empty_report(), transcript_raw=transcript,
        mode="extract", last_asked_field=None, lang="hi-IN",
    )
    assert "crop" in patch_res.changes


@pytest.mark.parametrize(
    ("transcript", "field", "value", "raw"),
    [
        ("parson se patte peele hain", "since_when", {"amount": 2, "unit": "day"}, "parson se"),
        ("khet ka chauthai hissa kharab hai", "area_affected", {"unit": "fraction", "share_of_plot": 0.25}, "chauthai hissa"),
    ],
)
async def test_golden_case30_inferred_number_from_spoken_word_is_kept(
    tmp_path: Path, transcript: str, field: str, value: dict, raw: str
) -> None:
    gw = _mock_gw(tmp_path, {"intent": "add_info", field: {"changed": True, "value": value, "raw": raw}})
    patch_res = await extract_turn_patch(
        llm=gw, session_id="s30", report=_empty_report(), transcript_raw=transcript,
        mode="extract", last_asked_field=None, lang="hi-IN",
    )
    assert field in patch_res.changes


@pytest.mark.parametrize(
    "transcript",
    ["fasal kharab hai kya karun", "problem aa gayi hai kya karu", "फसल खराब हो चुकी है क्या करूं", "my crop has a problem what should I do"],
)
def test_golden_case31_help_seeking_complaints_keep_symptom(transcript: str) -> None:
    hits = regex_extract_fields(normalize_transcript(transcript), lang="hi-IN")
    assert "symptom" in hits

@pytest.mark.parametrize("answer", ["2 एकड़ में समस्या है", "यह समस्या 3 दिनों से है"])
async def test_golden_case32_generic_answer_does_not_overwrite_real_symptom(tmp_path: Path, answer: str) -> None:
    """Real 2026-12-12 session: answering the area question replaced 'patte peele hain'."""
    gw = _mock_gw(tmp_path, {"intent": "add_info"})
    rep = _empty_report()
    rep.symptom = make_field_value("symptom", "patte peele hain", "patte peele hain", "t1")
    patch_res = await extract_turn_patch(
        llm=gw, session_id="s32", report=rep, transcript_raw=answer,
        mode="extract", last_asked_field="area_affected", lang="hi-IN",
    )
    assert "symptom" not in patch_res.changes

def test_golden_case33_motion_layer_review_guards() -> None:
    """Review work/adversarial-motion.md: dark-theme flash, no-JS-layer send, strip ownership."""
    web_dir = REPO_ROOT / "apps" / "web"
    styles_css = (web_dir / "styles.css").read_text(encoding="utf-8")
    app_js = (web_dir / "app.js").read_text(encoding="utf-8")
    flash = re.search(r"@keyframes fieldFlash\s*\{(.*?)\n\}", styles_css, flags=re.S)
    assert flash is not None
    assert "#FFFFFF" not in flash.group(1)  # must end on the theme surface, not hard white
    assert "cmScript.onerror" in app_js  # text send must work if claude-motion.js fails
    clear_fn = re.search(r"function clearDraftFarmerBubble\(\)\s*\{(.*?)\n  \}", app_js, flags=re.S)
    assert clear_fn is not None and "!isRecording" in clear_fn.group(1)
    assert "ClaudeMotion.greeting.show()" in app_js

def test_golden_case34_no_third_party_brand_mark() -> None:
    """2026-12-13: the motion layer drew Claude's orange starburst; KisanLog shows its own leaf mark."""
    web_dir = REPO_ROOT / "apps" / "web"
    index_html = (web_dir / "index.html").read_text(encoding="utf-8")
    motion_css = (web_dir / "claude-motion.css").read_text(encoding="utf-8")
    assert "data-cm-spark" not in index_html  # would inject the starburst SVG
    assert "kl-mark" in index_html
    assert "#D97757" not in motion_css.upper()
    assert "217, 119, 87" not in motion_css
