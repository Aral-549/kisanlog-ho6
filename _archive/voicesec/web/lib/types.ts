export type Severity = "critical" | "high" | "medium" | "low" | "info";
export type FindingSource = "static" | "argosx";
export type Lang = "en-IN" | "hi-IN";
export type AnalysisState = "queued" | "cloning" | "graphing" | "scanning" | "ready" | "failed";

// ---- RepoGraph (normalized from graphify-out/graph.json; fields in raw file vary by release) ----
export interface GraphNode {
  id: string;                    // raw Graphify node id, e.g. "api_auth_verify"
  label: string;                 // e.g. "verify()" or "auth.py"
  kind: "file" | "function" | "class" | "external" | "other";
  file?: string;                 // raw source_file
  line?: number;                 // parsed from source_location "L4" -> 4
  community?: number;
  degree: number;                // computed
  findingIds: string[];          // findings pinned here
}

export interface GraphEdge {
  id: string;                    // "source|relation|target|n"
  source: string;
  target: string;
  relation: string;              // raw: calls, imports, contains, references, ...
  confidence?: "EXTRACTED" | "INFERRED" | "AMBIGUOUS";
  confidenceScore?: number;
}

export interface RepoGraph {
  analysisId: string;
  repo: { url: string; owner: string; name: string; commit?: string };
  generatedWith: { tool: "graphify"; version?: string };
  stats: { rawNodes: number; rawEdges: number; shownNodes: number; shownEdges: number; truncated: boolean };
  nodes: GraphNode[];
  edges: GraphEdge[];
}

// ---- SecurityFinding ----
export interface SecurityFinding {
  id: string;                    // stable: sha1(ruleId|file|line|evidenceHash).slice(0,12)
  source: FindingSource;         // "static" = VoiceSec scanner, "argosx" = ArgosX live scan
  ruleId: string;                // e.g. "SEC-002" or ArgosX finding id
  title: string;
  severity: Severity;
  category: "secret" | "injection" | "crypto" | "config" | "access-control" | "exposure" | "other";
  file?: string;
  line?: number;
  evidence: string;              // REDACTED snippet, max 240 chars; never raw secrets
  nodeId?: string;               // pinned graph node
  recommendation?: string;
  externalUrl?: string;          // e.g. ArgosX report link
  raw?: unknown;                 // untouched vendor payload for imports (not sent to LLM)
}

// ---- BlastRadius ----
export interface BlastRadius {
  findingId: string;
  originNodeId: string;
  depthLimit: number;            // default 4
  truncated: boolean;
  impacted: Array<{ nodeId: string; distance: number; viaRelation: string; path: string[] }>; // path = node ids origin..node
  edgesOnPaths: string[];        // GraphEdge.id values to animate
  files: string[];               // distinct files impacted
  summary: { nodes: number; files: number; maxDistance: number };
}

// ---- VoiceTurn ----
export interface VoiceSegment {
  text: string;
  nodeIds: string[];
  edgeIds?: string[];
}

export interface PruneCallReceipt {
  feature: "narrate" | "qa" | "patch" | "intent";
  cacheHit: boolean;
  cacheType?: string;            // from X-Prune-Cache-Type
  originalModel?: string;
  routedModel?: string;
  routeApplied?: boolean;
  tokensSaved?: number;
  costWithPruneUsd?: number;
  costWithoutPruneUsd?: number;
  shieldCode?: string;           // set if blocked
  receiptSignature?: string;
  receiptSigningKeyId?: string;
  at: string;
}

export interface VoiceTurn {
  id: string;
  role: "user" | "assistant";
  lang: Lang;
  transcript?: string;           // user turn: STT result
  intent?: "walkthrough" | "explain" | "blast" | "patch" | "other";
  segments?: VoiceSegment[];     // assistant turn: each <= 220 chars
  findingId?: string;
  fallbackUsed?: "cached" | "browser-tts" | "rules-intent";
  prune?: PruneCallReceipt;      // receipt for the call that produced this turn
  createdAt: string;             // ISO
}

// ---- PatchProposal + IntentReceipt ----
export interface PatchProposal {
  id: string;
  findingId: string;
  unifiedDiff: string;
  files: string[];
  appliesCleanly: boolean;       // result of git apply --check in the sandbox clone
  findingResolved?: boolean;     // scanner re-run on patched files found no match for the rule
  explanation: string;
  risk: "low" | "medium" | "high";
  prune?: PruneCallReceipt;
}

export interface IntentReceipt {
  id: string;
  version: 1;
  createdAt: string;
  repo: { url: string; commit?: string };
  spokenIntent: string;          // STT transcript or typed instruction
  findingId: string;
  blastRadius: { nodes: number; files: string[] };
  patch: { sha256: string; files: string[]; appliesCleanly: boolean; findingResolved?: boolean };
  model: { requested?: string; routed?: string };
  prune: { receiptSignature?: string; receiptSigningKeyId?: string; cacheHit?: boolean };
  verifyHint: "Verify the Prune signature at https://www.withprune.com/verify";
}

// ---- PruneMetrics ----
export interface PruneMetrics {
  analysisId?: string;
  calls: number;
  cacheHits: number;
  routedCalls: number;
  shieldBlocks: number;
  tokensSaved: number;
  costWithPruneUsd: number;
  costWithoutPruneUsd: number;
  savedUsd: number;              // max(0, without - with)
  byFeature: Record<string, { calls: number; cacheHits: number }>;
  last: PruneCallReceipt[];      // newest first, max 10
}
