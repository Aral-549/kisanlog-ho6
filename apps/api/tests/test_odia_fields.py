"""Odia typed text must fill crop and symptom, not only area and duration (PR #14 demo gap)."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from tests.test_stt_tts_and_api import _make_settings


def test_odia_yellow_paddy_fills_crop_and_symptom(tmp_path: Path) -> None:
    with TestClient(create_app(_make_settings(tmp_path))) as client:
        resp = client.post(
            "/api/turn-text",
            json={
                "sessionId": None,
                "requestId": "or-yellow",
                "text": "ମୋ ଧାନ ପତ୍ର ହଳଦିଆ ହେଉଛି, 2 ଏକର ଜମିରେ, 2 ସପ୍ତାହ ହେଲା",
                "lang": "or-IN",
            },
        )
    assert resp.status_code == 200
    report = resp.json()["report"]
    assert report["crop"]["value"] == "rice"
    assert not report["symptom"]["missing"]
    assert not report["area_affected"]["missing"]
    assert not report["since_when"]["missing"]
