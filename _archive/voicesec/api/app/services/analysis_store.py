"""In-memory and JSON-backed analysis state store + background pipeline runner."""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.schemas import (
    AnalysisState,
    AnalysisStatusResponse,
    BlastRadius,
    FeatureMetrics,
    GraphEdge,
    GraphNode,
    IntentReceipt,
    PatchProposal,
    PruneCallReceipt,
    PruneMetrics,
    RepoGraph,
    RepoMeta,
    SecurityFinding,
)
from app.services.blast_radius import compute_blast_radius
from app.services.graphify_adapter import (
    FixtureGraphProvider,
    GraphifyCliProvider,
    GraphProvider,
    build_display_graph,
    pin_findings_to_graph,
)
from app.services.redact import redact_text
from app.services.repo_fetcher import (
    cleanup_expired_workdirs,
    clone_repo,
    validate_live_url,
    validate_repo_url,
)
from app.services.static_scanner import SEVERITY_RANK, scan_repo
from app.settings import Settings

logger = logging.getLogger(__name__)


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


@dataclass
class AnalysisRecord:
    analysis_id: str
    repo_meta: RepoMeta
    live_url: str | None = None
    status: AnalysisState = "queued"
    progress: float = 0.0
    error: str | None = None
    repo_dir: Path | None = None
    graph: RepoGraph | None = None
    full_nodes: list[GraphNode] = field(default_factory=list)
    full_edges: list[GraphEdge] = field(default_factory=list)
    findings: list[SecurityFinding] = field(default_factory=list)
    blast_cache: dict[str, BlastRadius] = field(default_factory=dict)
    patches: dict[str, PatchProposal] = field(default_factory=dict)
    receipts: dict[str, IntentReceipt] = field(default_factory=dict)
    is_replay: bool = False
    events: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    event_cond: asyncio.Condition = field(default_factory=asyncio.Condition)

    def to_status(self) -> AnalysisStatusResponse:
        return AnalysisStatusResponse(
            status=self.status,
            progress=self.progress,
            error=self.error,
        )


class MetricsRegistry:
    """Thread/async-safe Prune call telemetry store (never fabricates metrics)."""

    def __init__(self) -> None:
        self._records: dict[str, list[PruneCallReceipt]] = {}
        self._global: list[PruneCallReceipt] = []

    def record(self, analysis_id: str, receipt: PruneCallReceipt) -> None:
        self._global.append(receipt)
        self._records.setdefault(analysis_id, []).append(receipt)

    def snapshot(self, analysis_id: str | None = None) -> PruneMetrics:
        items = (
            self._records.get(analysis_id, [])
            if analysis_id is not None
            else self._global
        )
        calls = len(items)
        cache_hits = sum(1 for r in items if r.cacheHit)
        routed_calls = sum(1 for r in items if r.routeApplied)
        shield_blocks = sum(1 for r in items if r.shieldCode)
        tokens_saved = sum(r.tokensSaved or 0 for r in items)
        cost_with = round(sum(r.costWithPruneUsd or 0.0 for r in items), 6)
        cost_without = round(sum(r.costWithoutPruneUsd or 0.0 for r in items), 6)
        saved_usd = round(max(0.0, cost_without - cost_with), 6)

        by_feature: dict[str, FeatureMetrics] = {}
        for r in items:
            fm = by_feature.setdefault(r.feature, FeatureMetrics())
            fm.calls += 1
            if r.cacheHit:
                fm.cacheHits += 1

        last_ten = list(reversed(items[-10:]))
        return PruneMetrics(
            analysisId=analysis_id,
            calls=calls,
            cacheHits=cache_hits,
            routedCalls=routed_calls,
            shieldBlocks=shield_blocks,
            tokensSaved=tokens_saved,
            costWithPruneUsd=cost_with,
            costWithoutPruneUsd=cost_without,
            savedUsd=saved_usd,
            byFeature=by_feature,
            last=last_ten,
        )


class AnalysisStore:
    """Coordinates repository analysis jobs, persistence under WORK_DIR, and fixture replay."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.analyses: dict[str, AnalysisRecord] = {}
        self.metrics = MetricsRegistry()
        self.tasks: set[asyncio.Task[None]] = set()

    def _persist_json(self, analysis_id: str, name: str, payload: Any) -> None:
        try:
            out_dir = self.settings.WORK_DIR / analysis_id
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / name).write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except OSError as exc:
            logger.warning("Failed to persist %s for %s: %s", name, analysis_id, exc)

    async def _emit(self, record: AnalysisRecord, event_name: str, data: dict[str, Any]) -> None:
        async with record.event_cond:
            record.events.append((event_name, data))
            record.event_cond.notify_all()

    async def start_analysis(self, repo_url: str, live_url: str | None = None) -> AnalysisRecord:
        repo_meta = validate_repo_url(repo_url)
        validated_live: str | None = None
        if live_url:
            if self.settings.DEMO_MODE:
                validated_live = live_url.strip()
            else:
                validated_live = validate_live_url(live_url)

        analysis_id = uuid.uuid4().hex[:12]
        record = AnalysisRecord(
            analysis_id=analysis_id,
            repo_meta=repo_meta,
            live_url=validated_live,
            status="queued",
            progress=0.05,
        )
        self.analyses[analysis_id] = record
        await self._emit(record, "status", record.to_status().model_dump())

        task = asyncio.create_task(self._run_pipeline(record))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return record

    async def load_demo_fixture(self) -> AnalysisRecord:
        """Load pre-recorded fixture graph + findings with zero network calls."""
        fixtures_dir = self.settings.FIXTURES_DIR
        graph_path = fixtures_dir / "demo-target.graph.json"
        findings_path = fixtures_dir / "demo-target.findings.json"

        raw_graph = json.loads(graph_path.read_text(encoding="utf-8"))
        raw_findings = json.loads(findings_path.read_text(encoding="utf-8"))

        analysis_id = f"demo-{uuid.uuid4().hex[:8]}"
        graph = RepoGraph.model_validate(raw_graph)
        graph.analysisId = analysis_id
        findings = [SecurityFinding.model_validate(item) for item in raw_findings]
        findings.sort(
            key=lambda f: (
                SEVERITY_RANK.get(f.severity, 99),
                f.ruleId,
                f.file or "",
                f.line or 0,
            )
        )

        full_nodes = list(graph.nodes)
        full_edges = list(graph.edges)
        pin_findings_to_graph(findings, full_nodes)
        display_graph = build_display_graph(
            analysis_id=analysis_id,
            repo_meta=graph.repo,
            full_nodes=full_nodes,
            full_edges=full_edges,
            graphify_version=graph.generatedWith.version,
        )

        demo_repo_dir = fixtures_dir / "demo-target"
        record = AnalysisRecord(
            analysis_id=analysis_id,
            repo_meta=graph.repo,
            status="ready",
            progress=1.0,
            repo_dir=demo_repo_dir if demo_repo_dir.exists() else None,
            graph=display_graph,
            full_nodes=full_nodes,
            full_edges=full_edges,
            findings=findings,
            is_replay=True,
        )
        self.analyses[analysis_id] = record
        await self._emit(record, "status", record.to_status().model_dump())
        await self._emit(
            record,
            "graph_ready",
            {"analysisId": analysis_id, "nodes": len(display_graph.nodes), "replay": True},
        )
        await self._emit(
            record,
            "findings_ready",
            {"analysisId": analysis_id, "count": len(findings), "replay": True},
        )
        return record

    async def _run_pipeline(self, record: AnalysisRecord) -> None:
        try:
            if self.settings.DEMO_MODE:
                fixture_rec = await self.load_demo_fixture()
                record.repo_meta = fixture_rec.repo_meta
                record.repo_dir = fixture_rec.repo_dir
                record.graph = fixture_rec.graph.model_copy(
                    update={"analysisId": record.analysis_id}
                )
                record.full_nodes = fixture_rec.full_nodes
                record.full_edges = fixture_rec.full_edges
                record.findings = fixture_rec.findings
                record.is_replay = True
                record.status = "ready"
                record.progress = 1.0
                await self._emit(
                    record,
                    "graph_ready",
                    {"analysisId": record.analysis_id, "nodes": len(record.graph.nodes), "replay": True},
                )
                await self._emit(
                    record,
                    "findings_ready",
                    {"analysisId": record.analysis_id, "count": len(record.findings), "replay": True},
                )
                await self._emit(record, "status", record.to_status().model_dump())
                return

            await asyncio.to_thread(cleanup_expired_workdirs, self.settings.WORK_DIR)

            record.status = "cloning"
            record.progress = 0.2
            await self._emit(record, "status", record.to_status().model_dump())

            repo_dir, commit = await asyncio.to_thread(
                clone_repo,
                record.repo_meta,
                self.settings.WORK_DIR,
                record.analysis_id,
            )
            record.repo_dir = repo_dir
            record.repo_meta = record.repo_meta.model_copy(update={"commit": commit})

            record.status = "graphing"
            record.progress = 0.5
            await self._emit(record, "status", record.to_status().model_dump())

            out_dir = self.settings.WORK_DIR / record.analysis_id
            provider: GraphProvider = GraphifyCliProvider(self.settings.GRAPHIFY_BIN)
            try:
                parsed = await provider.build(
                    record.analysis_id,
                    record.repo_meta,
                    repo_dir,
                    out_dir,
                )
            except Exception as exc:
                logger.warning(
                    "Graphify CLI failed for %s (%s); falling back to fixture graph",
                    record.analysis_id,
                    redact_text(str(exc)),
                )
                fallback = FixtureGraphProvider(self.settings.FIXTURES_DIR)
                parsed = await fallback.build(
                    record.analysis_id,
                    record.repo_meta,
                    repo_dir,
                    out_dir,
                )
                record.is_replay = True

            record.full_nodes = parsed.full_nodes
            record.full_edges = parsed.full_edges
            record.graph = parsed.repo_graph
            await self._emit(
                record,
                "graph_ready",
                {
                    "analysisId": record.analysis_id,
                    "nodes": len(record.graph.nodes),
                    "replay": record.is_replay,
                },
            )

            record.status = "scanning"
            record.progress = 0.8
            await self._emit(record, "status", record.to_status().model_dump())

            findings = await asyncio.to_thread(scan_repo, repo_dir)
            pin_findings_to_graph(findings, record.full_nodes)
            record.findings = findings

            priority_ids = {f.nodeId for f in findings if f.nodeId}
            record.graph = build_display_graph(
                analysis_id=record.analysis_id,
                repo_meta=record.repo_meta,
                full_nodes=record.full_nodes,
                full_edges=record.full_edges,
                graphify_version=parsed.repo_graph.generatedWith.version,
                priority_node_ids=priority_ids,
            )

            self._persist_json(
                record.analysis_id,
                "graph.json",
                record.graph.model_dump(exclude_none=True),
            )
            self._persist_json(
                record.analysis_id,
                "findings.json",
                [f.model_dump(exclude_none=True) for f in record.findings],
            )

            await self._emit(
                record,
                "findings_ready",
                {"analysisId": record.analysis_id, "count": len(record.findings)},
            )

            record.status = "ready"
            record.progress = 1.0
            await self._emit(record, "status", record.to_status().model_dump())
        except Exception as exc:
            logger.exception("Analysis %s failed", record.analysis_id)
            record.status = "failed"
            record.progress = 1.0
            record.error = redact_text(str(exc))[:300]
            await self._emit(record, "status", record.to_status().model_dump())

    def get_record(self, analysis_id: str) -> AnalysisRecord | None:
        return self.analyses.get(analysis_id)

    def get_blast_radius(self, record: AnalysisRecord, finding_id: str) -> BlastRadius | None:
        if finding_id in record.blast_cache:
            return record.blast_cache[finding_id]
        finding = next((f for f in record.findings if f.id == finding_id), None)
        if finding is None:
            return None
        blast = compute_blast_radius(finding, record.full_nodes, record.full_edges)
        record.blast_cache[finding_id] = blast
        return blast

    def merge_argos_findings(self, record: AnalysisRecord, imported: list[SecurityFinding]) -> int:
        existing_ids = {f.id for f in record.findings}
        added = 0
        for item in imported:
            if item.id not in existing_ids:
                record.findings.append(item)
                existing_ids.add(item.id)
                added += 1
        record.findings.sort(
            key=lambda f: (
                SEVERITY_RANK.get(f.severity, 99),
                f.ruleId,
                f.file or "",
                f.line or 0,
            )
        )
        pin_findings_to_graph(record.findings, record.full_nodes)
        return added

    def cleanup_all(self) -> None:
        if self.settings.WORK_DIR.exists():
            shutil.rmtree(self.settings.WORK_DIR, ignore_errors=True)
