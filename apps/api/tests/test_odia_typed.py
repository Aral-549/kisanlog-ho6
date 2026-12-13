"""Odia has no Gnani speech: typed text must work over REST, reply in Odia, and escalate."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.templates import get_escalation_message
from tests.test_stt_tts_and_api import _make_settings


def test_odia_typed_turn_over_rest(tmp_path: Path) -> None:
    with TestClient(create_app(_make_settings(tmp_path))) as client:
        resp = client.post(
            "/api/turn-text",
            json={"sessionId": None, "requestId": "or-1", "text": "ଖେତରେ ପଙ୍ଗପାଳ ଆସିଛି", "lang": "or-IN"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["report"]["escalation"]["escalate"] is True
        assert get_escalation_message("or-IN") in data["reply"]["text"]
        assert "shakyFields" in data and isinstance(data["processingMs"], int)


def test_web_offers_odia_as_typed_only() -> None:
    root = Path(__file__).resolve().parents[3] / "apps" / "web"
    html = (root / "index.html").read_text(encoding="utf-8")
    js = (root / "app.js").read_text(encoding="utf-8")
    assert 'value="or-IN" data-typed-only="true"' in html
    assert "isTypedOnly()" in js and "typedOnlyPlaceholder" in js
