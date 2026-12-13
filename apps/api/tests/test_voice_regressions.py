"""Competition configuration, transport language contracts and report integrity."""
from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.dialog import DialogManager
from app.llm import LlmGateway
from app.main import create_app
from app.store import ReportStore
from app.stt_proxy import (
    build_gnani_stream_headers,
    language_options,
    reply_language,
    transcribe_clip_rest,
)
from app.templates import get_escalation_message

FIELDS = ("crop", "sowing_date", "growth_stage", "symptom", "area_affected", "since_when")
SCENARIO = "Paddy, sowing date 1 November 2026, tillering stage, yellow leaves, affected area 2 acres, symptoms since 2 weeks."


@pytest.mark.parametrize("selection,locale,candidates", [
    ("hi-IN", "hi-IN", []), ("en-IN", "en-IN", []),
    ("hi-IN,en-IN", "indic-auto", ["hi-IN", "en-IN"]),
    (" hi-IN, en-IN,hi-IN ", "indic-auto", ["hi-IN", "en-IN"]),
    ("indic-auto", "indic-auto", []),
    ("ta-IN,en-IN", "indic-auto", ["ta-IN", "en-IN"]),
])
async def test_independent_rest_and_stream_language_contracts(selection, locale, candidates):
    cfg = Settings(GNANI_API_KEY="synthetic-key")
    headers = build_gnani_stream_headers(cfg, selection)
    assert headers["lang_code"] == locale
    assert headers["x-model"] == "prisma-v3.0"
    assert "language_code" not in headers and "multi_lang_codes" not in headers
    assert headers.get("x-language-candidates") == (",".join(candidates) if candidates else None)
    received = {}

    class FakeClient:
        async def post(self, url, **kwargs):
            received.update(kwargs)
            return httpx.Response(200, json={"transcript": "synthetic paddy", "detected_language_code": "hi-IN"})

    assert await transcribe_clip_rest(cfg, b"\0\0" * 1000, lang=selection, is_raw_pcm=True, client=FakeClient()) == ("synthetic paddy", "hi-IN")
    data = received["data"]
    assert data["language_code"] == locale
    assert data.get("multi_lang_codes") == (",".join(candidates) if candidates else None)
    assert "x-language-candidates" not in data
    assert received["files"]["audio_file"][1].startswith(b"RIFF")


@pytest.mark.parametrize("selection", ["od-IN", "auto", "hi-IN,indic-auto", "hi-IN,en-IN,bn-IN,ta-IN,te-IN", "hi-IN,", ""])
def test_invalid_language_selections_rejected(selection):
    with pytest.raises(ValueError):
        language_options(selection)


def test_reply_locale_is_never_auto_or_a_list():
    assert reply_language(None, "indic-auto") == "hi-IN"
    assert reply_language("en-IN", "hi-IN,en-IN") == "en-IN"
    assert reply_language("indic-auto", "hi-IN,en-IN") == "hi-IN"


def test_escalation_copy_is_a_review_flag_not_an_officer_notification():
    assert "flagged for agriculture officer review" in get_escalation_message("en-IN")
    assert "no notification has been sent" in get_escalation_message("en-IN")
    assert "अधिकारी को सूचना नहीं भेजी गई" in get_escalation_message("hi-IN")


def test_competition_blocks_optional_providers_even_with_keys(monkeypatch):
    monkeypatch.setenv("COMPETITION_MODE", "1")
    monkeypatch.setenv("AWS_BEDROCK_ENABLED", "1")
    monkeypatch.setenv("PRUNE_API_KEY", "synthetic-prune")
    monkeypatch.setenv("PRUNE_MODEL", "optional-model")
    get_settings.cache_clear()
    cfg = get_settings()
    assert cfg.COMPETITION_MODE
    assert not cfg.AWS_BEDROCK_ENABLED
    assert not cfg.PRUNE_API_KEY and not cfg.PRUNE_MODEL
    get_settings.cache_clear()


async def test_correction_confirm_duplicate_and_saved_immutability(tmp_path: Path):
    cfg = Settings(DEMO_MODE=True, COMPETITION_MODE=True, SQLITE_PATH=tmp_path / "reports.db")
    store = ReportStore(cfg.SQLITE_PATH)
    manager = DialogManager(cfg, store, LlmGateway(cfg))
    sid = manager.create_session(lang="en-IN").session_id
    first = await manager.process_turn(session_id=sid, transcript_raw=SCENARIO, stt_path="text", lang="en-IN", request_id="one")
    assert all(not getattr(first.report, field).missing for field in FIELDS)
    assert first.report.sowing_date.value.iso == "2026-11-01"
    before = {field: getattr(first.report, field).model_dump() for field in FIELDS}
    correction = dict(session_id=sid, transcript_raw="No, affected area is 5 acres", stt_path="text", lang="en-IN", request_id="two")
    second, duplicate = await asyncio.gather(manager.process_turn(**correction), manager.process_turn(**correction))
    assert second.report.area_affected.value.amount == 5
    assert second.changedFields == ["area_affected"]
    for field in FIELDS:
        if field != "area_affected":
            assert getattr(second.report, field).model_dump() == before[field]
    assert second.model_dump() == duplicate.model_dump()
    assert len(manager.sessions[sid].turns) == 2
    final = await manager.process_turn(session_id=sid, transcript_raw="Yes, correct", stt_path="text", lang="en-IN", request_id="three")
    assert final.state == "LOGGED"
    assert final.report.status == "logged"
    assert not final.report.escalation.escalate
    assert store.list_reports()[0].area_affected.value.amount == 5
    await manager.process_turn(session_id=sid, transcript_raw="No, 9 acres", stt_path="text", lang="en-IN", request_id="four")
    assert len(manager.sessions[sid].turns) == 3
    assert store.list_reports()[0].area_affected.value.amount == 5


def test_no_key_never_returns_synthetic_voice_transcript(tmp_path: Path):
    cfg = Settings(SQLITE_PATH=tmp_path / "reports.db", DEMO_MODE=False, GNANI_API_KEY="", COMPETITION_MODE=True)
    client = TestClient(create_app(cfg))
    with client.websocket_connect("/ws/stt?lang=hi-IN,en-IN") as ws:
        assert ws.receive_json()["type"] == "error"


def test_rest_empty_speech_preserves_report_and_api_snapshot(tmp_path: Path):
    cfg = Settings(SQLITE_PATH=tmp_path / "reports.db", DEMO_MODE=True, COMPETITION_MODE=True)
    client = TestClient(create_app(cfg))
    initial = client.post("/api/turn-text", json={"text": SCENARIO, "lang": "en-IN"}).json()
    with patch("app.main.transcribe_clip_rest", new=AsyncMock(return_value=("", None))):
        response = client.post("/api/stt-clip", data={"sessionId": initial["sessionId"], "lang": "indic-auto"}, files={"audio_file": ("clip.pcm", b"00", "application/octet-stream")})
    assert response.status_code == 200
    result = response.json()
    for field in FIELDS:
        assert result["state"]["report"][field] == initial["report"][field]
    assert result["turn_final"]["detectedLanguage"] == "hi-IN"
    assert client.get("/api/session/" + initial["sessionId"]).status_code == 200
    assert client.get("/api/session/does-not-exist").status_code == 404


def test_vercel_reports_honest_capabilities(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    cfg = Settings(SQLITE_PATH=tmp_path / "reports.db", DEMO_MODE=True, COMPETITION_MODE=True)
    health = TestClient(create_app(cfg)).get("/api/health").json()
    assert not health["streamingAvailable"]
    assert health["temporaryStorage"]
