"""API integration tests including DEMO_MODE zero-network guarantee (Acceptance A8)."""

from __future__ import annotations

import socket
import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings


def _make_settings(tmp_path: Path, *, demo_mode: bool = True, env: str = "development") -> Settings:
    return Settings(
        WORK_DIR=tmp_path / "work",
        FIXTURES_DIR=Path(__file__).resolve().parents[3] / "fixtures",
        DEMO_MODE=demo_mode,
        ENVIRONMENT=env,
        ALLOWED_ORIGINS=["http://localhost:3000"],
    )


def test_health_and_demo_fixture_endpoints(tmp_path: Path) -> None:
    app = create_app(_make_settings(tmp_path, demo_mode=False))
    client = TestClient(app)

    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["ok"] is True
    assert body["demoMode"] is False
    assert set(body["sponsors"].keys()) == {"graphify", "argosx", "gnani", "prune"}

    demo = client.get("/api/demo/fixture")
    assert demo.status_code == 200
    analysis_id = demo.json()["analysisId"]

    status_resp = client.get(f"/api/analyze/{analysis_id}")
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] == "ready"

    graph_resp = client.get(f"/api/analyze/{analysis_id}/graph")
    assert graph_resp.status_code == 200
    assert len(graph_resp.json()["nodes"]) >= 10

    findings_resp = client.get(f"/api/analyze/{analysis_id}/findings")
    assert findings_resp.status_code == 200
    findings = findings_resp.json()
    assert len(findings) >= 5
    for f in findings:
        assert f["nodeId"] is not None

    worst_id = findings[0]["id"]
    blast_resp = client.get(f"/api/analyze/{analysis_id}/blast/{worst_id}")
    assert blast_resp.status_code == 200
    assert blast_resp.json()["originNodeId"] == findings[0]["nodeId"]

    metrics_resp = client.get(f"/api/metrics?analysisId={analysis_id}")
    assert metrics_resp.status_code == 200
    assert metrics_resp.json()["calls"] == 0


def test_demo_mode_makes_zero_outbound_network_calls(tmp_path: Path, monkeypatch) -> None:
    app = create_app(_make_settings(tmp_path, demo_mode=True))
    client = TestClient(app)

    real_socket = socket.socket

    def guarded_connect(*_args, **_kwargs):
        raise AssertionError("Outbound network call attempted in DEMO_MODE=1")

    monkeypatch.setattr(real_socket, "connect", guarded_connect)

    accepted = client.post(
        "/api/analyze",
        json={"repoUrl": "https://github.com/voicesec-demo/voicesec-demo-target"},
    )
    assert accepted.status_code == 202
    analysis_id = accepted.json()["analysisId"]

    for _ in range(20):
        st = client.get(f"/api/analyze/{analysis_id}").json()
        if st["status"] == "ready":
            break
        time.sleep(0.05)

    assert st["status"] == "ready"
    events = client.get(f"/api/analyze/{analysis_id}/events")
    assert events.status_code == 200
    assert "event: graph_ready" in events.text
    assert "event: findings_ready" in events.text


def test_invalid_url_and_production_hardening(tmp_path: Path) -> None:
    app = create_app(_make_settings(tmp_path, demo_mode=False, env="production"))
    client = TestClient(app)

    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404

    bad = client.post("/api/analyze", json={"repoUrl": "http://localhost/evil"})
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "INVALID_URL"

    missing = client.get("/api/analyze/does-not-exist")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "NOT_FOUND"
