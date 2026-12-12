"""Tests for Gnani TTS spacing/cache, REST STT fallback, WS proxy, and HTTP security."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient

from app.config import Settings
from app.gnani_tts import GnaniTtsQueue, build_silent_wav
from app.main import create_app


def _make_settings(tmp_path: Path, *, demo_mode: bool = True) -> Settings:
    return Settings(
        GNANI_API_KEY="test-key",
        SQLITE_PATH=tmp_path / "reports.db",
        FIXTURES_DIR=tmp_path / "fixtures",
        WEB_DIR=Path(__file__).resolve().parents[3] / "apps" / "web",
        DEMO_MODE=demo_mode,
        AWS_BEDROCK_ENABLED=False,
    )


async def test_tts_queue_enforces_1s_spacing_and_caches_by_sha1(tmp_path: Path) -> None:
    cfg = _make_settings(tmp_path, demo_mode=False)
    fake_now = [100.0]
    sleeps: list[float] = []
    call_times: list[float] = []

    async def fake_sleep(dur: float) -> None:
        sleeps.append(dur)
        fake_now[0] += dur

    wav_sample = build_silent_wav(0.1)

    class FakeHttpClient:
        async def post(self, url, **_kwargs):
            call_times.append(fake_now[0])
            req = httpx.Request("POST", url)
            if len(call_times) == 2:
                return httpx.Response(429, request=req)
            return httpx.Response(200, request=req, content=wav_sample)

    q = GnaniTtsQueue(
        cfg,
        client=FakeHttpClient(),  # type: ignore[arg-type]
        min_interval=1.05,
        now_fn=lambda: fake_now[0],
        sleep_fn=fake_sleep,
    )

    a1 = await q.synthesize("First phrase", lang="hi-IN")
    assert a1 == wav_sample
    # Second distinct phrase immediately -> spaced >= 1.05s, hits 429 once -> backs off 1.2s + 1.05s
    a2 = await q.synthesize("Second phrase", lang="hi-IN")
    assert a2 == wav_sample
    assert call_times[1] - call_times[0] >= 1.0
    assert call_times[2] - call_times[1] >= 1.0

    # Repeat first phrase -> hits cache, zero new HTTP calls!
    count_before = len(call_times)
    a1_cached = await q.synthesize("First phrase", lang="hi-IN")
    assert a1_cached == wav_sample
    assert len(call_times) == count_before


def test_pwa_routes_security_headers_and_rest_fallback(tmp_path: Path) -> None:
    cfg = _make_settings(tmp_path, demo_mode=False)
    app = create_app(cfg)
    client = TestClient(app)

    home = client.get("/")
    assert home.status_code == 200
    assert "KisanLog" in home.text
    assert home.headers.get("x-frame-options") == "DENY"
    assert home.headers.get("x-content-type-options") == "nosniff"
    assert "microphone=(self)" in home.headers.get("permissions-policy", "")

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["gnaniConfigured"] is True

    wav_data = build_silent_wav(0.2, 16000)
    with patch(
        "app.main.transcribe_clip_rest",
        new=AsyncMock(return_value=("Mera dhan hai, do acre mein peele patte hain.", "hi-IN")),
    ):
        resp = client.post(
            "/api/stt-clip",
            data={"lang": "hi-IN,en-IN", "isRawPcm": "false"},
            files={"audio_file": ("clip.wav", wav_data, "audio/wav")},
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["turn_final"]["sttPath"] == "rest"
    assert body["state"]["report"]["crop"]["value"] == "rice"


def test_ws_stt_demo_mode_end_turn(tmp_path: Path) -> None:
    cfg = _make_settings(tmp_path, demo_mode=True)
    app = create_app(cfg)
    client = TestClient(app)

    with client.websocket_connect("/ws/stt?lang=hi-IN,en-IN") as ws:
        msg1 = json.loads(ws.receive_text())
        assert msg1["type"] == "fallback"
        state1 = json.loads(ws.receive_text())
        assert state1["type"] == "state"

        ws.send_text(json.dumps({"type": "end_turn"}))
        final_msg = json.loads(ws.receive_text())
        assert final_msg["type"] == "turn_final"
        assert final_msg["sttPath"] == "fixture"
        state2 = json.loads(ws.receive_text())
        assert state2["type"] == "state"
        assert state2["session"]["report"]["crop"]["value"] == "rice"


def test_ws_stt_live_proxy_path_commits_and_streams_frames(tmp_path: Path) -> None:
    cfg = _make_settings(tmp_path, demo_mode=False)
    app = create_app(cfg)
    client = TestClient(app)

    sent_frames: list[bytes | str] = []

    class FakeGnaniWs:
        def __init__(self) -> None:
            self._msgs = [
                json.dumps(
                    {
                        "type": "transcript",
                        "text": "Mera dhan hai, 2 acre mein peele patte hain.",
                        "segment_id": "seg-1",
                        "is_final": True,
                        "detected_language_code": "hi-IN",
                    }
                )
            ]

        def __aiter__(self):
            return self

        async def __anext__(self):
            while not self._msgs:
                import asyncio

                await asyncio.sleep(0.05)
            return self._msgs.pop(0)

        async def send(self, item):
            sent_frames.append(item)

        async def close(self):
            return None

    with patch(
        "app.stt_proxy.websockets.connect",
        new=AsyncMock(return_value=FakeGnaniWs()),
    ):
        with client.websocket_connect("/ws/stt?lang=hi-IN,en-IN") as ws:
            ready = json.loads(ws.receive_text())
            assert ready["type"] == "ready"
            _init_state = json.loads(ws.receive_text())

            # Send 1500 raw PCM bytes -> should emit 1024 frame + 1024 padded frame on end_turn + commit
            ws.send_bytes(b"\x01\x02" * 750)
            ws.send_text(json.dumps({"type": "end_turn"}))

            partial = json.loads(ws.receive_text())
            assert partial["type"] == "partial"

            final_msg = json.loads(ws.receive_text())
            assert final_msg["type"] == "turn_final"
            assert final_msg["sttPath"] == "stream"

            state_msg = json.loads(ws.receive_text())
            assert state_msg["session"]["report"]["crop"]["value"] == "rice"

    binary_frames = [f for f in sent_frames if isinstance(f, bytes)]
    text_frames = [json.loads(f) for f in sent_frames if isinstance(f, str)]
    assert len(binary_frames) == 2
    assert all(len(f) == 1024 for f in binary_frames)
    assert any(t.get("type") == "commit" for t in text_frames)
