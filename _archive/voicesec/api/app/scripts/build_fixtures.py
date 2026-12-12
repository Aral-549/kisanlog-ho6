"""Generate deterministic demo-target.graph.json and demo-target.findings.json fixtures."""

from __future__ import annotations

import asyncio
import json
import shutil

from app.schemas import RepoMeta
from app.services.graphify_adapter import (
    GraphifyCliProvider,
    build_display_graph,
    pin_findings_to_graph,
)
from app.services.static_scanner import scan_repo
from app.settings import get_settings


async def build() -> None:
    settings = get_settings()
    fixtures_dir = settings.FIXTURES_DIR
    demo_repo = fixtures_dir / "demo-target"
    tmp_out = settings.WORK_DIR / "_fixture_build"
    if tmp_out.exists():
        shutil.rmtree(tmp_out, ignore_errors=True)
    tmp_out.mkdir(parents=True, exist_ok=True)

    repo_meta = RepoMeta(
        url="https://github.com/voicesec-demo/voicesec-demo-target",
        owner="voicesec-demo",
        name="voicesec-demo-target",
        commit="demo001",
    )

    provider = GraphifyCliProvider(settings.GRAPHIFY_BIN)
    parsed = await provider.build("demo-target", repo_meta, demo_repo, tmp_out)
    findings = scan_repo(demo_repo)
    pin_findings_to_graph(findings, parsed.full_nodes)
    priority_ids = {f.nodeId for f in findings if f.nodeId}
    display_graph = build_display_graph(
        analysis_id="demo-target",
        repo_meta=repo_meta,
        full_nodes=parsed.full_nodes,
        full_edges=parsed.full_edges,
        graphify_version=parsed.repo_graph.generatedWith.version,
        priority_node_ids=priority_ids,
    )

    (fixtures_dir / "demo-target.graph.json").write_text(
        json.dumps(display_graph.model_dump(exclude_none=True), indent=2) + "\n",
        encoding="utf-8",
    )
    (fixtures_dir / "demo-target.findings.json").write_text(
        json.dumps([f.model_dump(exclude_none=True) for f in findings], indent=2) + "\n",
        encoding="utf-8",
    )

    shutil.rmtree(tmp_out, ignore_errors=True)
    print(
        f"Generated demo-target.graph.json ({len(display_graph.nodes)} nodes, {len(display_graph.edges)} edges) "
        f"and demo-target.findings.json ({len(findings)} findings)."
    )


def main() -> None:
    asyncio.run(build())


if __name__ == "__main__":
    main()
