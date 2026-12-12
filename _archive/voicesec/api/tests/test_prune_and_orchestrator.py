"""Tests for Prune client telemetry tap, Shield blocks, narration caps, and patch safety."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import openai
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.analysis_store import MetricsRegistry
from app.services.orchestrator import Orchestrator
from app.services.prune_client import PruneLlmProvider
from app.settings import Settings


def _make_settings(tmp_path: Path, *, demo_mode: bool = False) -> Settings:
    return Settings(
        PRUNE_API_KEY="prune_test_placeholder_0000",
        PRUNE_MODEL_FAST="fast-model",
        PRUNE_MODEL_STRONG="strong-model",
        WORK_DIR=tmp_path / "work",
        FIXTURES_DIR=Path(__file__).resolve().parents[3] / "fixtures",
        DEMO_MODE=demo_mode,
        ALLOWED_ORIGINS=["http://localhost:3000"],
    )


class _FakeRawResponse:
    def __init__(self, headers: dict[str, str], payload: dict) -> None:
        self.headers = headers
        self._payload = payload

    def parse(self):
        content = self._payload["choices"][0]["message"]["content"]
        meta = self._payload.get("prune_metadata")
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
            model_dump=lambda: {"prune_metadata": meta},
        )


def test_prune_metrics_match_real_responses_and_shield_blocks(tmp_path: Path) -> None:
    cfg = _make_settings(tmp_path, demo_mode=False)
    app = create_app(cfg)
    store = app.state.store
    metrics: MetricsRegistry = store.metrics

    calls_seen: list[dict] = []

    class FakeCompletions:
        async def create(self, **kwargs):
            calls_seen.append(kwargs)
            idx = len(calls_seen)
            if idx == 1:
                return _FakeRawResponse(
                    headers={"X-Prune-Cache-Hit": "false", "X-Prune-Route-Applied": "false"},
                    payload={
                        "choices": [
                            {
                                "message": {
                                    "content": json.dumps(
                                        {
                                            "segments": [
                                                {
                                                    "text": "SQL injection sits inside login_and_charge and flows up to checkout. " * 5,
                                                    "nodeIds": ["api_auth_login_and_charge", "hallucinated_node"],
                                                }
                                            ]
                                        }
                                    )
                                }
                            }
                        ],
                        "prune_metadata": {
                            "cache_hit": False,
                            "original_model": "fast-model",
                            "routed_model": "fast-model",
                            "tokens_saved": 0,
                            "cost_with_prune_usd": 0.002,
                            "cost_without_prune_usd": 0.004,
                            "receipt_signature": "sig-1",
                        },
                    },
                )
            if idx == 2:
                return _FakeRawResponse(
                    headers={
                        "X-Prune-Cache-Hit": "true",
                        "X-Prune-Cache-Type": "exact",
                        "X-Prune-Route-Applied": "true",
                        "X-Prune-Routed-Model": "mini-fast",
                    },
                    payload={
                        "choices": [
                            {
                                "message": {
                                    "content": json.dumps(
                                        {
                                            "segments": [
                                                {
                                                    "text": "Cached walkthrough for login_and_charge.",
                                                    "nodeIds": ["api_auth_login_and_charge"],
                                                }
                                            ]
                                        }
                                    )
                                }
                            }
                        ],
                        "prune_metadata": {
                            "cache_hit": True,
                            "route_applied": True,
                            "routed_model": "mini-fast",
                            "tokens_saved": 350,
                            "cost_with_prune_usd": 0.0,
                            "cost_without_prune_usd": 0.004,
                            "receipt_signature": "sig-2",
                        },
                    },
                )
            req = httpx.Request("POST", "https://api.withprune.com/v1/chat/completions")
            resp = httpx.Response(
                400,
                request=req,
                headers={"X-Prune-Shield-Code": "INJECTION_DETECTED"},
                json={"code": "INJECTION_DETECTED", "error": "blocked"},
            )
            raise openai.APIStatusError("Shield blocked", response=resp, body={"code": "INJECTION_DETECTED"})

    fake_client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(with_raw_response=FakeCompletions()))
    )
    provider = PruneLlmProvider(cfg, metrics, client=fake_client)  # type: ignore[arg-type]

    orch = Orchestrator(store)
    orch._get_llm_provider = lambda: provider  # type: ignore[method-assign]
    app.state.orchestrator = orch

    client = TestClient(app)
    demo_id = client.get("/api/demo/fixture").json()["analysisId"]
    findings = client.get(f"/api/analyze/{demo_id}/findings").json()
    sql_finding = next(f for f in findings if f["ruleId"] == "VUL-001")

    # Call 1: miss + drops hallucinated nodeId + caps segment <= 220 chars
    r1 = client.post(
        f"/api/analyze/{demo_id}/narrate",
        json={"findingId": sql_finding["id"], "lang": "en-IN"},
    )
    assert r1.status_code == 200
    seg1 = r1.json()["segments"][0]
    assert len(seg1["text"]) <= 220
    assert seg1["nodeIds"] == ["api_auth_login_and_charge"]

    # Call 2: hit
    r2 = client.post(
        f"/api/analyze/{demo_id}/narrate",
        json={"findingId": sql_finding["id"], "lang": "en-IN"},
    )
    assert r2.status_code == 200
    assert r2.json()["prune"]["cacheHit"] is True

    # Call 3: Shield block (no retry, returns template narration)
    r3 = client.post(
        f"/api/analyze/{demo_id}/narrate",
        json={"findingId": sql_finding["id"], "lang": "en-IN", "cache": "off"},
    )
    assert r3.status_code == 200
    assert r3.json()["fallbackUsed"] == "rules-intent"
    assert len(calls_seen) == 3  # Shield call was not retried

    # Metrics tap matches exact sum of recorded receipts (Acceptance A6)
    m = client.get(f"/api/metrics?analysisId={demo_id}").json()
    assert m["calls"] == 3
    assert m["cacheHits"] == 1
    assert m["routedCalls"] == 1
    assert m["shieldBlocks"] == 1
    assert m["tokensSaved"] == 350
    assert abs(m["savedUsd"] - 0.006) < 1e-6


def test_patch_checks_paths_and_returns_intent_receipt(tmp_path: Path) -> None:
    cfg = _make_settings(tmp_path, demo_mode=True)
    app = create_app(cfg)
    client = TestClient(app)

    demo_id = client.get("/api/demo/fixture").json()["analysisId"]
    findings = client.get(f"/api/analyze/{demo_id}/findings").json()
    sql_finding = next(f for f in findings if f["ruleId"] == "VUL-001")

    res = client.post(
        f"/api/analyze/{demo_id}/patch",
        json={"findingId": sql_finding["id"], "instruction": "Patch SQL injection"},
    )
    assert res.status_code == 200
    body = res.json()
    patch = body["patch"]
    receipt = body["receipt"]
    assert patch["appliesCleanly"] is True
    assert patch["files"] == ["api/auth.py"]
    assert "cur.execute(" in patch["unifiedDiff"]
    assert len(receipt["patch"]["sha256"]) == 64

    fetched = client.get(f"/api/analyze/{demo_id}/receipt/{patch['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == receipt["id"]

    # Path check rejects escaping or out-of-scope files (Acceptance A7)
    orch = Orchestrator(app.state.store)
    record = app.state.store.get_record(demo_id)
    bad_diff = "--- a/../../etc/passwd\n+++ b/../../etc/passwd\n@@ -1 +1 @@\n-a\n+b\n"
    _files, ok, _ = orch._validate_and_check_diff(
        record.repo_dir, bad_diff, ["api/auth.py"], record.findings[0]
    )
    assert ok is False
