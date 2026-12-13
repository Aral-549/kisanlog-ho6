"""ArgosX scan fixes: no password endpoint, demo farmer in one request, greeting TTS fallback."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

PW = "a-long-test-password"


def _client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(Settings(SQLITE_PATH=tmp_path / "r.db", OFFICER_PASSWORD=PW, DEMO_MODE=True)))


def test_demo_hint_endpoint_is_gone(tmp_path: Path) -> None:
    c = _client(tmp_path)
    resp = c.get("/api/officer/demo-hint")
    assert resp.status_code == 404
    assert "password" not in resp.text.lower() or "not found" in resp.text.lower()


def test_demo_farmer_needs_officer_and_runs_all_turns(tmp_path: Path) -> None:
    c = _client(tmp_path)
    body = {"block": "SYN-BLOCK-A", "turns": ["Mere dhan ke patte peele ho rahe hain, 2 acre mein", "Nahi, teen acre"]}
    assert c.post("/api/demo/farmer", json=body).status_code == 401
    assert c.post("/api/officer/login", json={"password": PW}).status_code == 200
    resp = c.post("/api/demo/farmer", json=body)
    assert resp.status_code == 200
    sid = resp.json()["sessionId"]
    reports = c.get("/api/reports").json()
    rep = next(r for r in reports if r["sessionId"] == sid)
    assert rep["block"] == "SYN-BLOCK-A"
    assert rep["area_affected"]["display"] == "3 acre"
    assert any(h["field"] == "area_affected" and h["old"] == "2 acre" for h in rep["history"])


def test_demo_farmer_rejects_bad_input(tmp_path: Path) -> None:
    c = _client(tmp_path)
    c.post("/api/officer/login", json={"password": PW})
    assert c.post("/api/demo/farmer", json={"block": "Mumbai", "turns": ["x"]}).status_code == 422
    assert c.post("/api/demo/farmer", json={"block": "SYN-BLOCK-A", "turns": []}).status_code == 422
    assert c.post("/api/demo/farmer", json={"block": "SYN-BLOCK-A", "turns": ["a"] * 5}).status_code == 422


def test_tts_greeting_phrase_is_fallback_for_unknown_session(tmp_path: Path) -> None:
    c = _client(tmp_path)
    resp = c.get("/api/tts", params={"replyId": "rep-missing", "sessionId": "sess-missing", "phrase": "greeting", "lang": "en-IN"})
    # Text is found (no 404); without a TTS key the synth step may answer 503.
    assert resp.status_code in (200, 503)
    missing = c.get("/api/tts", params={"replyId": "rep-missing", "sessionId": "sess-missing"})
    assert missing.status_code == 404
