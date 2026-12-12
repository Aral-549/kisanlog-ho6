"use client";

import dagre from "@dagrejs/dagre";
import {
  Background,
  Controls,
  Handle,
  MarkerType,
  MiniMap,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useMemo,
  useState,
} from "react";

import type { BlastRadius, GraphEdge, GraphNode, RepoGraph } from "@/lib/types";

const NODE_WIDTH = 216;
const NODE_HEIGHT = 72;

export interface CodeNodeData extends Record<string, unknown> {
  graphNode: GraphNode;
  isOrigin: boolean;
  isImpacted: boolean;
  hopDistance?: number;
  isPulsing: boolean;
  isDimmed: boolean;
}

type CodeFlowNode = Node<CodeNodeData, "codeNode">;

function CodeNode({ data }: NodeProps<CodeFlowNode>) {
  const { graphNode, isOrigin, isImpacted, hopDistance, isPulsing, isDimmed } = data;

  const classes = [
    "rf-code-node",
    isDimmed ? "dimmed" : "",
    isOrigin ? "origin" : "",
    isImpacted ? "impacted" : "",
    isPulsing ? "pulsing" : "",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <div className={classes}>
      <Handle
        type="target"
        position={Position.Left}
        style={{ background: "#525866", border: "none", width: 6, height: 6 }}
      />
      <div className="rf-node-top">
        <span>{graphNode.kind}</span>
        <span style={{ display: "inline-flex", gap: "4px", alignItems: "center" }}>
          {isOrigin ? (
            <span className="rf-node-badge">ORIGIN</span>
          ) : typeof hopDistance === "number" ? (
            <span className="rf-node-hop">+{hopDistance}</span>
          ) : null}
          {graphNode.findingIds.length > 0 ? (
            <span className="rf-node-badge">{graphNode.findingIds.length}F</span>
          ) : null}
        </span>
      </div>
      <div className="rf-node-label" title={graphNode.label}>
        {graphNode.label}
      </div>
      <div className="rf-node-file" title={graphNode.file ?? graphNode.id}>
        {graphNode.file
          ? `${graphNode.file}${graphNode.line ? `:${graphNode.line}` : ""}`
          : graphNode.id}
      </div>
      <Handle
        type="source"
        position={Position.Right}
        style={{ background: "#525866", border: "none", width: 6, height: 6 }}
      />
    </div>
  );
}

const nodeTypes = {
  codeNode: CodeNode,
};

function computeLayout(
  rawNodes: GraphNode[],
  rawEdges: GraphEdge[],
): Map<string, { x: number; y: number }> {
  const g = new dagre.graphlib.Graph();
  g.setDefaultEdgeLabel(() => ({}));
  g.setGraph({ rankdir: "LR", nodesep: 34, ranksep: 84, marginx: 32, marginy: 32 });

  for (const node of rawNodes) {
    g.setNode(node.id, { width: NODE_WIDTH, height: NODE_HEIGHT });
  }
  for (const edge of rawEdges) {
    if (edge.source !== edge.target) {
      g.setEdge(edge.source, edge.target);
    }
  }

  dagre.layout(g);

  const positions = new Map<string, { x: number; y: number }>();
  for (const node of rawNodes) {
    const pos = g.node(node.id) as { x: number; y: number } | undefined;
    positions.set(node.id, {
      x: (pos?.x ?? 0) - NODE_WIDTH / 2,
      y: (pos?.y ?? 0) - NODE_HEIGHT / 2,
    });
  }
  return positions;
}

function edgeDash(confidence?: GraphEdge["confidence"]): string | undefined {
  if (confidence === "INFERRED") return "6 4";
  if (confidence === "AMBIGUOUS") return "2 4";
  return undefined;
}

export interface GraphCanvasHandle {
  pulse: (nodeIds: string[]) => void;
  fitAll: () => void;
}

interface GraphCanvasProps {
  graph: RepoGraph | null;
  blastRadius: BlastRadius | null;
  pulsingNodeIds?: string[];
  onNodeClick?: (node: GraphNode) => void;
  onLoadDemo?: () => void;
  busy?: boolean;
}

const GraphCanvasInner = forwardRef<GraphCanvasHandle, GraphCanvasProps>(
  function GraphCanvasInner(
    {
      graph,
      blastRadius,
      pulsingNodeIds = [],
      onNodeClick,
      onLoadDemo,
      busy = false,
    },
    ref,
  ) {
    const { fitView } = useReactFlow();
    const [imperativePulseIds, setImperativePulseIds] = useState<string[]>([]);

    const activePulseSet = useMemo(
      () => new Set([...pulsingNodeIds, ...imperativePulseIds]),
      [pulsingNodeIds, imperativePulseIds],
    );

    const layoutPositions = useMemo(() => {
      if (!graph) return new Map<string, { x: number; y: number }>();
      return computeLayout(graph.nodes, graph.edges);
    }, [graph]);

    const impactedMap = useMemo(() => {
      const map = new Map<string, number>();
      if (blastRadius) {
        for (const item of blastRadius.impacted) {
          map.set(item.nodeId, item.distance);
        }
      }
      return map;
    }, [blastRadius]);

    const blastEdgeSet = useMemo(
      () => new Set(blastRadius?.edgesOnPaths ?? []),
      [blastRadius],
    );

    const hasSelection = Boolean(blastRadius);

    const nodes: CodeFlowNode[] = useMemo(() => {
      if (!graph) return [];
      return graph.nodes.map((gn) => {
        const isOrigin = blastRadius?.originNodeId === gn.id;
        const hopDistance = impactedMap.get(gn.id);
        const isImpacted = typeof hopDistance === "number";
        const isPulsing = activePulseSet.has(gn.id);
        const isDimmed =
          hasSelection && !isOrigin && !isImpacted && !isPulsing;

        return {
          id: gn.id,
          type: "codeNode",
          position: layoutPositions.get(gn.id) ?? { x: 0, y: 0 },
          data: {
            graphNode: gn,
            isOrigin,
            isImpacted,
            hopDistance,
            isPulsing,
            isDimmed,
          },
        };
      });
    }, [graph, blastRadius, impactedMap, activePulseSet, hasSelection, layoutPositions]);

    const edges: Edge[] = useMemo(() => {
      if (!graph) return [];
      return graph.edges.map((ge) => {
        const onBlast = blastEdgeSet.has(ge.id);
        const strokeColor = onBlast ? "#ff5a26" : "#49505e";
        return {
          id: ge.id,
          source: ge.source,
          target: ge.target,
          label: onBlast ? ge.relation : undefined,
          animated: onBlast,
          markerEnd: {
            type: MarkerType.ArrowClosed,
            color: strokeColor,
            width: 14,
            height: 14,
          },
          style: {
            stroke: strokeColor,
            strokeWidth: onBlast ? 2.4 : 1.2,
            strokeDasharray: edgeDash(ge.confidence),
            strokeOpacity: hasSelection && !onBlast ? 0.22 : 0.9,
          },
          labelStyle: {
            fill: "#f2efe9",
            fontSize: 10,
            fontFamily: "var(--font-mono)",
          },
          labelBgStyle: {
            fill: "#131519",
          },
        };
      });
    }, [graph, blastEdgeSet, hasSelection]);

    const fitAll = useCallback(() => {
      fitView({ padding: 0.2, duration: 300 });
    }, [fitView]);

    const pulse = useCallback(
      (nodeIds: string[]) => {
        setImperativePulseIds(nodeIds);
        if (nodeIds.length > 0) {
          fitView({
            nodes: nodeIds.map((id) => ({ id })),
            padding: 0.4,
            duration: 360,
          });
        }
      },
      [fitView],
    );

    useImperativeHandle(ref, () => ({ pulse, fitAll }), [pulse, fitAll]);

    useEffect(() => {
      if (graph && graph.nodes.length > 0) {
        const timer = window.setTimeout(() => {
          fitView({ padding: 0.18, duration: 280 });
        }, 60);
        return () => window.clearTimeout(timer);
      }
      return undefined;
    }, [graph?.analysisId, fitView, graph]);

    useEffect(() => {
      if (pulsingNodeIds.length > 0) {
        fitView({
          nodes: pulsingNodeIds.map((id) => ({ id })),
          padding: 0.4,
          duration: 360,
        });
      }
    }, [pulsingNodeIds, fitView]);

    return (
      <section className="graph-stage" aria-label="Interactive Code Graph">
        {graph ? (
          <div className="graph-hud">
            <div className="graph-chip-group">
              <span className="hud-chip">
                Graphify {graph.generatedWith.version ?? "CLI"} ·{" "}
                {graph.stats.shownNodes}/{graph.stats.rawNodes} nodes
                {graph.stats.truncated ? " (capped)" : ""}
              </span>
              <span className="hud-chip">
                Edges: solid = EXTRACTED · dashed = INFERRED
              </span>
            </div>
            <div className="graph-chip-group">
              <button
                type="button"
                className="hud-chip hud-chip-btn"
                onClick={fitAll}
              >
                Fit Graph
              </button>
            </div>
          </div>
        ) : null}

        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          onNodeClick={(_evt, node) => {
            onNodeClick?.(node.data.graphNode);
          }}
          fitView
          minZoom={0.15}
          maxZoom={2}
          proOptions={{ hideAttribution: true }}
        >
          <Background color="#1d2129" gap={22} size={1} />
          <Controls showInteractive={false} />
          <MiniMap
            bgColor="#0b0c0e"
            maskColor="rgba(11, 12, 14, 0.72)"
            nodeColor={(n) => {
              const d = n.data as CodeNodeData | undefined;
              if (d?.isOrigin) return "#ff4757";
              if (d?.isImpacted) return "#ff5a26";
              return "#393f4d";
            }}
          />
        </ReactFlow>

        {!graph ? (
          <div className="empty-stage-card">
            <div className="empty-stage-inner">
              <span
                className="mono"
                style={{ fontSize: "0.75rem", color: "var(--accent)", textTransform: "uppercase" }}
              >
                Blast-Radius Security Console
              </span>
              <h2 className="display" style={{ margin: 0, fontSize: "1.9rem", lineHeight: 1.05 }}>
                Trace what breaks before you patch.
              </h2>
              <p style={{ margin: 0, color: "var(--muted)", fontSize: "0.95rem" }}>
                Paste any public GitHub repository above to build an AST code graph with
                Graphify, pin static findings onto call nodes, and walk through the reverse
                dependency blast radius.
              </p>
              {onLoadDemo ? (
                <div>
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={onLoadDemo}
                    disabled={busy}
                  >
                    Load Seeded Demo Repo
                  </button>
                </div>
              ) : null}
            </div>
          </div>
        ) : null}
      </section>
    );
  },
);

export const GraphCanvas = forwardRef<GraphCanvasHandle, GraphCanvasProps>(
  function GraphCanvas(props, ref) {
    return (
      <ReactFlowProvider>
        <GraphCanvasInner ref={ref} {...props} />
      </ReactFlowProvider>
    );
  },
);
