"""Tests for Graphify parsing (links & edges), finding pinning, display cap, and blast radius."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from app.schemas import RepoMeta, SecurityFinding
from app.services.blast_radius import compute_blast_radius
from app.services.graphify_adapter import (
    build_display_graph,
    parse_graph_json,
    pin_findings_to_graph,
)


def _repo_meta() -> RepoMeta:
    return RepoMeta(url="https://github.com/org/sample", owner="org", name="sample")


def test_parse_graph_supports_edges_fallback_and_sample_nodes() -> None:
    raw = {
        "nodes": [
            {
                "id": "api_auth_verify",
                "label": "verify()",
                "_callable": True,
                "source_file": "api/auth.py",
                "source_location": "L4",
                "community": 0,
            },
            {
                "id": "api_auth_login",
                "label": "login()",
                "_callable": True,
                "source_file": "api/auth.py",
                "source_location": "L7",
                "community": 0,
            },
            {
                "id": "sqlite3",
                "label": "sqlite3",
                "external": True,
                "source_file": "",
            },
        ],
        "edges": [
            {
                "source": "api_auth_login",
                "target": "api_auth_verify",
                "relation": "calls",
                "confidence": "EXTRACTED",
                "confidence_score": 1.0,
            }
        ],
    }

    parsed = parse_graph_json(raw, analysis_id="a1", repo_meta=_repo_meta())
    by_id = {n.id: n for n in parsed.full_nodes}
    assert by_id["api_auth_verify"].kind == "function"
    assert by_id["api_auth_verify"].line == 4
    assert by_id["api_auth_verify"].degree == 1
    assert by_id["sqlite3"].kind == "external"
    assert len(parsed.full_edges) == 1
    assert parsed.full_edges[0].confidence == "EXTRACTED"


def test_blast_radius_matches_graphify_affected_on_5_file_sample() -> None:
    sample_graph = (
        Path(__file__).resolve().parents[3]
        / "spikes"
        / "sample_repo"
        / "graphify-out"
        / "graph.json"
    )
    assert sample_graph.exists(), "Run spikes/spike_graphify.sh to generate sample_repo graph.json"

    raw = json.loads(sample_graph.read_text(encoding="utf-8"))
    parsed = parse_graph_json(raw, analysis_id="sample", repo_meta=_repo_meta())

    finding = SecurityFinding(
        id="findverify01",
        source="static",
        ruleId="VUL-001",
        title="Verify bug",
        severity="high",
        category="injection",
        file="api/auth.py",
        line=4,
        evidence="verify()",
    )
    pin_findings_to_graph([finding], parsed.full_nodes)
    assert finding.nodeId == "api_auth_verify"

    blast = compute_blast_radius(finding, parsed.full_nodes, parsed.full_edges, depth_limit=3)
    impacted_ids = {item.nodeId for item in blast.impacted}
    assert {"api_auth_login", "api_main_handler", "api_main"}.issubset(impacted_ids)
    assert "api/main.py" in blast.files
    assert "api/routes.py" in blast.files
    assert blast.edgesOnPaths

    graphify_bin = shutil.which("graphify") or str(Path.home() / ".local" / "bin" / "graphify")
    if Path(graphify_bin).exists():
        proc = subprocess.run(
            [graphify_bin, "affected", "verify", "--depth", "3", "--graph", str(sample_graph)],
            capture_output=True,
            text=True,
            timeout=15,
            shell=False,
        )
        assert proc.returncode == 0
        for expected in ("login()", "handler()", "main.py"):
            assert expected in proc.stdout


def test_blast_radius_isolated_node_and_synthesized_file_node() -> None:
    raw = {"nodes": [{"id": "only_py", "label": "only.py", "source_file": "only.py", "source_location": "L1"}], "links": []}
    parsed = parse_graph_json(raw, analysis_id="iso", repo_meta=_repo_meta())
    finding = SecurityFinding(
        id="env001",
        source="static",
        ruleId="SEC-006",
        title="Committed .env",
        severity="high",
        category="secret",
        file=".env",
        line=1,
        evidence="KEY=abcd••••",
    )
    pin_findings_to_graph([finding], parsed.full_nodes)
    assert finding.nodeId is not None
    assert any(n.id == finding.nodeId for n in parsed.full_nodes)

    blast = compute_blast_radius(finding, parsed.full_nodes, parsed.full_edges)
    assert blast.impacted == []
    assert blast.summary.nodes == 0


def test_display_graph_caps_at_400_while_preserving_pinned_nodes() -> None:
    raw_nodes = [
        {
            "id": f"fn_{i}",
            "label": f"fn_{i}()",
            "_callable": True,
            "source_file": "big.py",
            "source_location": f"L{i + 1}",
        }
        for i in range(450)
    ]
    raw_links = [
        {"source": f"fn_{i}", "target": "fn_0", "relation": "calls"}
        for i in range(1, 450)
    ]
    parsed = parse_graph_json({"nodes": raw_nodes, "links": raw_links}, analysis_id="cap", repo_meta=_repo_meta())
    pinned = SecurityFinding(
        id="pin449",
        source="static",
        ruleId="VUL-002",
        title="eval",
        severity="high",
        category="injection",
        file="big.py",
        line=450,
        evidence="eval(x)",
    )
    pin_findings_to_graph([pinned], parsed.full_nodes)
    display = build_display_graph(
        analysis_id="cap",
        repo_meta=_repo_meta(),
        full_nodes=parsed.full_nodes,
        full_edges=parsed.full_edges,
        priority_node_ids={pinned.nodeId} if pinned.nodeId else set(),
    )
    assert display.stats.truncated is True
    assert len(display.nodes) == 400
    assert any(n.id == pinned.nodeId for n in display.nodes)
