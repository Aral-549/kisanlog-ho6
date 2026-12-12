"""Deterministic reverse-BFS blast radius calculator over Graphify links."""

from __future__ import annotations

from collections import deque

from app.schemas import BlastRadius, BlastSummary, GraphEdge, GraphNode, ImpactedNode, SecurityFinding

IMPACT_RELATIONS = frozenset(
    {
        "calls",
        "indirect_call",
        "references",
        "imports",
        "imports_from",
        "dynamic_import",
        "re_exports",
        "inherits",
        "extends",
        "implements",
        "uses",
        "mixes_in",
        "embeds",
        "defines",
        "requires",
    }
)


def compute_blast_radius(
    finding: SecurityFinding,
    nodes: list[GraphNode],
    edges: list[GraphEdge],
    *,
    depth_limit: int = 4,
    node_cap: int = 60,
) -> BlastRadius:
    """Compute reverse BFS impact over dependency/call links from finding's pinned node."""
    node_map = {n.id: n for n in nodes}
    origin_id = finding.nodeId or ""
    if not origin_id or origin_id not in node_map:
        return BlastRadius(
            findingId=finding.id,
            originNodeId=origin_id,
            depthLimit=depth_limit,
            truncated=False,
            impacted=[],
            edgesOnPaths=[],
            files=[finding.file] if finding.file else [],
            summary=BlastSummary(nodes=0, files=1 if finding.file else 0, maxDistance=0),
        )

    reverse_adj: dict[str, list[tuple[str, GraphEdge]]] = {}
    for edge in edges:
        if edge.relation in IMPACT_RELATIONS:
            reverse_adj.setdefault(edge.target, []).append((edge.source, edge))

    for nbrs in reverse_adj.values():
        nbrs.sort(
            key=lambda pair: (
                -(node_map[pair[0]].degree if pair[0] in node_map else 0),
                pair[0],
                pair[1].relation,
            )
        )

    visited: set[str] = {origin_id}
    impacted: list[ImpactedNode] = []
    edges_on_paths: list[str] = []
    seen_edge_ids: set[str] = set()
    truncated = False

    queue: deque[tuple[str, int, list[str]]] = deque([(origin_id, 0, [origin_id])])

    while queue:
        curr_id, dist, path = queue.popleft()
        if dist >= depth_limit:
            continue

        for prev_id, edge in reverse_adj.get(curr_id, []):
            if prev_id in visited or prev_id not in node_map:
                continue
            if len(impacted) >= node_cap:
                truncated = True
                break
            visited.add(prev_id)
            next_dist = dist + 1
            next_path = [*path, prev_id]
            impacted.append(
                ImpactedNode(
                    nodeId=prev_id,
                    distance=next_dist,
                    viaRelation=edge.relation,
                    path=next_path,
                )
            )
            if edge.id not in seen_edge_ids:
                seen_edge_ids.add(edge.id)
                edges_on_paths.append(edge.id)
            queue.append((prev_id, next_dist, next_path))

        if truncated:
            break

    files_seen: list[str] = []
    origin_file = node_map[origin_id].file or finding.file
    if origin_file:
        files_seen.append(origin_file)
    for item in impacted:
        f = node_map[item.nodeId].file
        if f and f not in files_seen:
            files_seen.append(f)

    max_dist = max((item.distance for item in impacted), default=0)
    return BlastRadius(
        findingId=finding.id,
        originNodeId=origin_id,
        depthLimit=depth_limit,
        truncated=truncated,
        impacted=impacted,
        edgesOnPaths=edges_on_paths,
        files=files_seen,
        summary=BlastSummary(nodes=len(impacted), files=len(files_seen), maxDistance=max_dist),
    )
