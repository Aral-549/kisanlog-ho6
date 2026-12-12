"""Graphify CLI adapter and defensive graph.json normalizer."""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from app.schemas import (
    EdgeConfidence,
    GeneratedWith,
    GraphEdge,
    GraphNode,
    GraphStats,
    NodeKind,
    RepoGraph,
    RepoMeta,
    SecurityFinding,
)

MAX_DISPLAY_NODES = 400
GRAPHIFY_TIMEOUT_SECONDS = 60

_FILE_EXTENSIONS = {
    ".py",
    ".pyw",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".go",
    ".rs",
    ".java",
    ".rb",
    ".php",
    ".c",
    ".cpp",
    ".h",
    ".cs",
    ".kt",
    ".swift",
    ".scala",
    ".sh",
}

_LINE_RE = re.compile(r"^L?(\d+)$")


@dataclass
class ParsedGraphResult:
    """Full parsed graph plus display-capped RepoGraph."""

    repo_graph: RepoGraph
    full_nodes: list[GraphNode]
    full_edges: list[GraphEdge]


class GraphProvider(Protocol):
    async def build(
        self,
        analysis_id: str,
        repo_meta: RepoMeta,
        repo_dir: Path,
        out_dir: Path,
    ) -> ParsedGraphResult: ...


def _norm_path(raw_path: Any) -> str | None:
    if not raw_path or not isinstance(raw_path, str):
        return None
    cleaned = raw_path.replace("\\", "/").strip()
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned or None


def _parse_line(raw_loc: Any) -> int | None:
    if raw_loc is None:
        return None
    if isinstance(raw_loc, int):
        return raw_loc
    if isinstance(raw_loc, str):
        match = _LINE_RE.match(raw_loc.strip())
        if match:
            return int(match.group(1))
    return None


def _has_known_file_ext(label: str) -> bool:
    suffix = Path(label).suffix.lower()
    return suffix in _FILE_EXTENSIONS


def _infer_kind(raw_node: dict[str, Any], label: str, source_file: str | None) -> NodeKind:
    raw_type = str(raw_node.get("type") or "").lower()
    is_external = raw_node.get("external") is True or raw_type == "external"
    is_callable = bool(raw_node.get("_callable"))

    if is_external or (not source_file and not _has_known_file_ext(label)):
        return "external"
    if raw_type == "class":
        return "class"
    if is_callable or label.endswith("()"):
        return "function"
    if _has_known_file_ext(label) and not is_callable:
        return "file"
    if label and label[0].isupper() and "(" not in label and "." not in label:
        return "class"
    if source_file:
        return "other"
    return "other"


def _normalize_confidence(raw_conf: Any) -> EdgeConfidence | None:
    if not isinstance(raw_conf, str):
        return None
    upper = raw_conf.strip().upper()
    if upper in {"EXTRACTED", "INFERRED", "AMBIGUOUS"}:
        return upper  # type: ignore[return-value]
    return None


def parse_graph_json(
    raw: dict[str, Any],
    *,
    analysis_id: str,
    repo_meta: RepoMeta,
    graphify_version: str | None = None,
    max_display_nodes: int = MAX_DISPLAY_NODES,
) -> ParsedGraphResult:
    """Parse raw graphify graph.json defensively (supports both `links` and `edges`)."""
    raw_nodes = raw.get("nodes") or []
    raw_links = raw.get("links")
    if raw_links is None:
        raw_links = raw.get("edges") or []

    nodes_by_id: dict[str, GraphNode] = {}
    for item in raw_nodes:
        if not isinstance(item, dict):
            continue
        if str(item.get("file_type") or "").lower() == "rationale":
            continue
        node_id = str(item.get("id") or "").strip()
        if not node_id:
            continue
        label = str(item.get("label") or item.get("norm_label") or node_id).strip()
        source_file = _norm_path(item.get("source_file") or item.get("file"))
        line = _parse_line(item.get("source_location") or item.get("line"))
        community = item.get("community")
        if not isinstance(community, int):
            community = None
        kind = _infer_kind(item, label, source_file)
        nodes_by_id[node_id] = GraphNode(
            id=node_id,
            label=label,
            kind=kind,
            file=source_file,
            line=line,
            community=community,
            degree=0,
            findingIds=[],
        )

    edges: list[GraphEdge] = []
    degrees: dict[str, int] = {nid: 0 for nid in nodes_by_id}
    for idx, link in enumerate(raw_links):
        if not isinstance(link, dict):
            continue
        src = str(link.get("source") or "").strip()
        tgt = str(link.get("target") or "").strip()
        if not src or not tgt or src not in nodes_by_id or tgt not in nodes_by_id:
            continue
        relation = str(link.get("relation") or "related_to").strip() or "related_to"
        conf = _normalize_confidence(link.get("confidence"))
        conf_score = link.get("confidence_score")
        if conf_score is None:
            conf_score = link.get("confidenceScore")
        score_val = float(conf_score) if isinstance(conf_score, (int, float)) else None
        edges.append(
            GraphEdge(
                id=f"{src}|{relation}|{tgt}|{idx}",
                source=src,
                target=tgt,
                relation=relation,
                confidence=conf,
                confidenceScore=score_val,
            )
        )
        degrees[src] = degrees.get(src, 0) + 1
        degrees[tgt] = degrees.get(tgt, 0) + 1

    for nid, deg in degrees.items():
        nodes_by_id[nid].degree = deg

    full_nodes = list(nodes_by_id.values())
    repo_graph = build_display_graph(
        analysis_id=analysis_id,
        repo_meta=repo_meta,
        full_nodes=full_nodes,
        full_edges=edges,
        graphify_version=graphify_version,
        max_nodes=max_display_nodes,
    )
    return ParsedGraphResult(repo_graph=repo_graph, full_nodes=full_nodes, full_edges=edges)


def build_display_graph(
    *,
    analysis_id: str,
    repo_meta: RepoMeta,
    full_nodes: list[GraphNode],
    full_edges: list[GraphEdge],
    graphify_version: str | None = None,
    priority_node_ids: set[str] | None = None,
    max_nodes: int = MAX_DISPLAY_NODES,
) -> RepoGraph:
    """Filter full graph to displayable subset <= max_nodes while preserving pinned & blast nodes."""
    priority = priority_node_ids or set()

    def _sort_key(n: GraphNode) -> tuple[int, int, int, str]:
        has_finding = 0 if (n.findingIds or n.id in priority) else 1
        is_file = 0 if n.kind == "file" else 1
        return (has_finding, is_file, -n.degree, n.id)

    candidates = [
        n
        for n in full_nodes
        if n.findingIds
        or n.id in priority
        or n.kind == "file"
        or n.degree >= 1
    ]
    if not candidates:
        candidates = list(full_nodes)

    candidates.sort(key=_sort_key)
    shown_nodes = candidates[:max_nodes]
    shown_ids = {n.id for n in shown_nodes}
    shown_edges = [e for e in full_edges if e.source in shown_ids and e.target in shown_ids]

    return RepoGraph(
        analysisId=analysis_id,
        repo=repo_meta,
        generatedWith=GeneratedWith(tool="graphify", version=graphify_version),
        stats=GraphStats(
            rawNodes=len(full_nodes),
            rawEdges=len(full_edges),
            shownNodes=len(shown_nodes),
            shownEdges=len(shown_edges),
            truncated=len(shown_nodes) < len(full_nodes),
        ),
        nodes=shown_nodes,
        edges=shown_edges,
    )


def pin_findings_to_graph(
    findings: list[SecurityFinding],
    full_nodes: list[GraphNode],
) -> list[SecurityFinding]:
    """Pin each finding to its nearest enclosing AST node or file node (synthesizing a file node if needed)."""
    nodes_by_id = {n.id: n for n in full_nodes}
    for n in full_nodes:
        n.findingIds = []

    by_file: dict[str, list[GraphNode]] = {}
    for n in full_nodes:
        if n.file:
            by_file.setdefault(_norm_path(n.file) or n.file, []).append(n)

    for finding in findings:
        if finding.nodeId and finding.nodeId in nodes_by_id:
            nodes_by_id[finding.nodeId].findingIds.append(finding.id)
            continue

        norm_file = _norm_path(finding.file)
        if not norm_file:
            continue

        file_nodes = by_file.get(norm_file, [])
        chosen: GraphNode | None = None

        if finding.line is not None and file_nodes:
            enclosing = [
                n
                for n in file_nodes
                if n.kind in {"function", "class"}
                and n.line is not None
                and n.line <= finding.line
            ]
            if enclosing:
                chosen = max(enclosing, key=lambda n: (n.line or 0, 1 if n.kind == "function" else 0))

        if chosen is None and file_nodes:
            file_kind_nodes = [n for n in file_nodes if n.kind == "file"]
            chosen = file_kind_nodes[0] if file_kind_nodes else file_nodes[0]

        if chosen is None:
            slug = re.sub(r"[^a-zA-Z0-9]+", "_", norm_file).strip("_").lower() or "root"
            syn_id = f"file_{slug}"
            suffix = 1
            while syn_id in nodes_by_id:
                suffix += 1
                syn_id = f"file_{slug}_{suffix}"
            chosen = GraphNode(
                id=syn_id,
                label=Path(norm_file).name,
                kind="file",
                file=norm_file,
                line=1,
                degree=0,
                findingIds=[],
            )
            full_nodes.append(chosen)
            nodes_by_id[chosen.id] = chosen
            by_file.setdefault(norm_file, []).append(chosen)

        finding.nodeId = chosen.id
        if finding.id not in chosen.findingIds:
            chosen.findingIds.append(finding.id)

    return findings


class GraphifyCliProvider:
    """Runs the open-source `graphify extract . --code-only` CLI in a subprocess."""

    def __init__(self, graphify_bin: str = "graphify") -> None:
        self.graphify_bin = graphify_bin
        self._version_cache: str | None = None

    def _resolve_bin(self) -> str:
        found = shutil.which(self.graphify_bin)
        if found:
            return found
        local_candidate = Path.home() / ".local" / "bin" / self.graphify_bin
        if local_candidate.exists():
            return str(local_candidate)
        return self.graphify_bin

    def _get_version(self, bin_path: str) -> str | None:
        if self._version_cache:
            return self._version_cache
        try:
            proc = subprocess.run(
                [bin_path, "--version"],
                capture_output=True,
                text=True,
                timeout=5,
                shell=False,
            )
            if proc.returncode == 0:
                self._version_cache = proc.stdout.strip().split()[-1]
                return self._version_cache
        except Exception:
            return None
        return None

    def _build_sync(
        self,
        analysis_id: str,
        repo_meta: RepoMeta,
        repo_dir: Path,
        out_dir: Path,
    ) -> ParsedGraphResult:
        bin_path = self._resolve_bin()
        out_dir.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ)
        env["PATH"] = f"{Path.home() / '.local' / 'bin'}:{env.get('PATH', '')}"

        cmd = [
            bin_path,
            "extract",
            ".",
            "--code-only",
            "--out",
            str(out_dir),
        ]
        proc = subprocess.run(
            cmd,
            cwd=str(repo_dir),
            capture_output=True,
            text=True,
            timeout=GRAPHIFY_TIMEOUT_SECONDS,
            shell=False,
            env=env,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "graphify extract failed").strip()
            raise RuntimeError(f"graphify extract failed: {err[:250]}")

        graph_json_path = out_dir / "graphify-out" / "graph.json"
        if not graph_json_path.exists():
            raise FileNotFoundError(f"Expected graph output not found at {graph_json_path}")

        raw = json.loads(graph_json_path.read_text(encoding="utf-8"))
        version = self._get_version(bin_path)
        return parse_graph_json(
            raw,
            analysis_id=analysis_id,
            repo_meta=repo_meta,
            graphify_version=version,
        )

    async def build(
        self,
        analysis_id: str,
        repo_meta: RepoMeta,
        repo_dir: Path,
        out_dir: Path,
    ) -> ParsedGraphResult:
        return await asyncio.to_thread(self._build_sync, analysis_id, repo_meta, repo_dir, out_dir)


class FixtureGraphProvider:
    """Loads pre-recorded RepoGraph fixture for DEMO_MODE or Graphify CLI fallback."""

    def __init__(self, fixtures_dir: Path) -> None:
        self.fixtures_dir = fixtures_dir

    async def build(
        self,
        analysis_id: str,
        repo_meta: RepoMeta,
        repo_dir: Path,
        out_dir: Path,
    ) -> ParsedGraphResult:
        graph_file = self.fixtures_dir / "demo-target.graph.json"
        raw = json.loads(graph_file.read_text(encoding="utf-8"))
        graph = RepoGraph.model_validate(raw)
        graph.analysisId = analysis_id
        return ParsedGraphResult(
            repo_graph=graph,
            full_nodes=list(graph.nodes),
            full_edges=list(graph.edges),
        )
