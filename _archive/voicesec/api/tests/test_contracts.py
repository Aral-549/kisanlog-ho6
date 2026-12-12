"""Contract validation across fixtures and Pydantic schemas (spec section 6 + A3)."""

from __future__ import annotations

import json
from pathlib import Path

from app.schemas import RepoGraph, SecurityFinding, VoiceTurn

FIXTURES_DIR = Path(__file__).resolve().parents[3] / "fixtures"
SEEDED_RAW_SECRETS = [
    "vsec_demo_secret_9f8e7d6c5b4a3210fedcba",
    "demo_public_exposed_token_123456",
]


def test_all_fixtures_validate_against_contracts() -> None:
    graph_raw = json.loads((FIXTURES_DIR / "demo-target.graph.json").read_text(encoding="utf-8"))
    graph = RepoGraph.model_validate(graph_raw)
    assert graph.stats.shownNodes == len(graph.nodes)

    findings_raw = json.loads((FIXTURES_DIR / "demo-target.findings.json").read_text(encoding="utf-8"))
    findings = [SecurityFinding.model_validate(item) for item in findings_raw]
    assert len(findings) >= 5
    node_ids = {n.id for n in graph.nodes}
    for f in findings:
        assert f.nodeId in node_ids

    narration_raw = json.loads((FIXTURES_DIR / "demo-target.narration.json").read_text(encoding="utf-8"))
    turn = VoiceTurn.model_validate(narration_raw)
    assert turn.segments
    for seg in turn.segments:
        assert len(seg.text) <= 220
        for nid in seg.nodeIds:
            assert nid in node_ids


def test_no_raw_secrets_in_json_fixtures() -> None:
    for fname in ("demo-target.graph.json", "demo-target.findings.json", "demo-target.narration.json"):
        raw_text = (FIXTURES_DIR / fname).read_text(encoding="utf-8")
        for secret in SEEDED_RAW_SECRETS:
            assert secret not in raw_text, f"Raw secret leaked into {fname}"
