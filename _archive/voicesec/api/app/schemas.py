"""Pydantic data contracts mirroring apps/web/lib/types.ts (spec section 6)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

Severity = Literal["critical", "high", "medium", "low", "info"]
FindingSource = Literal["static", "argosx"]
Lang = Literal["en-IN", "hi-IN"]
NodeKind = Literal["file", "function", "class", "external", "other"]
EdgeConfidence = Literal["EXTRACTED", "INFERRED", "AMBIGUOUS"]
FindingCategory = Literal[
    "secret", "injection", "crypto", "config", "access-control", "exposure", "other"
]
VoiceIntent = Literal["walkthrough", "explain", "blast", "patch", "other"]
FallbackUsed = Literal["cached", "browser-tts", "rules-intent"]
PruneFeature = Literal["narrate", "qa", "patch", "intent"]
AnalysisState = Literal["queued", "cloning", "graphing", "scanning", "ready", "failed"]
SponsorHealth = Literal["ok", "degraded", "off"]


class GraphNode(BaseModel):
    id: str
    label: str
    kind: NodeKind
    file: str | None = None
    line: int | None = None
    community: int | None = None
    degree: int = 0
    findingIds: list[str] = Field(default_factory=list)


class GraphEdge(BaseModel):
    id: str
    source: str
    target: str
    relation: str
    confidence: EdgeConfidence | None = None
    confidenceScore: float | None = None


class RepoMeta(BaseModel):
    url: str
    owner: str
    name: str
    commit: str | None = None


class GeneratedWith(BaseModel):
    tool: Literal["graphify"] = "graphify"
    version: str | None = None


class GraphStats(BaseModel):
    rawNodes: int
    rawEdges: int
    shownNodes: int
    shownEdges: int
    truncated: bool = False


class RepoGraph(BaseModel):
    analysisId: str
    repo: RepoMeta
    generatedWith: GeneratedWith
    stats: GraphStats
    nodes: list[GraphNode]
    edges: list[GraphEdge]


class SecurityFinding(BaseModel):
    id: str
    source: FindingSource
    ruleId: str
    title: str
    severity: Severity
    category: FindingCategory
    file: str | None = None
    line: int | None = None
    evidence: str = Field(..., max_length=240)
    nodeId: str | None = None
    recommendation: str | None = None
    externalUrl: str | None = None
    raw: Any = None


class ImpactedNode(BaseModel):
    nodeId: str
    distance: int
    viaRelation: str
    path: list[str]


class BlastSummary(BaseModel):
    nodes: int
    files: int
    maxDistance: int


class BlastRadius(BaseModel):
    findingId: str
    originNodeId: str
    depthLimit: int = 4
    truncated: bool = False
    impacted: list[ImpactedNode]
    edgesOnPaths: list[str]
    files: list[str]
    summary: BlastSummary


class VoiceSegment(BaseModel):
    text: str = Field(..., max_length=220)
    nodeIds: list[str] = Field(default_factory=list)
    edgeIds: list[str] | None = None


class PruneCallReceipt(BaseModel):
    feature: PruneFeature
    cacheHit: bool
    cacheType: str | None = None
    originalModel: str | None = None
    routedModel: str | None = None
    routeApplied: bool | None = None
    tokensSaved: int | None = None
    costWithPruneUsd: float | None = None
    costWithoutPruneUsd: float | None = None
    shieldCode: str | None = None
    receiptSignature: str | None = None
    receiptSigningKeyId: str | None = None
    at: str


class VoiceTurn(BaseModel):
    id: str
    role: Literal["user", "assistant"]
    lang: Lang
    transcript: str | None = None
    intent: VoiceIntent | None = None
    segments: list[VoiceSegment] | None = None
    findingId: str | None = None
    fallbackUsed: FallbackUsed | None = None
    prune: PruneCallReceipt | None = None
    createdAt: str


class PatchProposal(BaseModel):
    id: str
    findingId: str
    unifiedDiff: str
    files: list[str]
    appliesCleanly: bool
    findingResolved: bool | None = None
    explanation: str
    risk: Literal["low", "medium", "high"]
    prune: PruneCallReceipt | None = None


class ReceiptRepo(BaseModel):
    url: str
    commit: str | None = None


class ReceiptBlast(BaseModel):
    nodes: int
    files: list[str]


class ReceiptPatch(BaseModel):
    sha256: str
    files: list[str]
    appliesCleanly: bool
    findingResolved: bool | None = None


class ReceiptModel(BaseModel):
    requested: str | None = None
    routed: str | None = None


class ReceiptPrune(BaseModel):
    receiptSignature: str | None = None
    receiptSigningKeyId: str | None = None
    cacheHit: bool | None = None


class IntentReceipt(BaseModel):
    id: str
    version: Literal[1] = 1
    createdAt: str
    repo: ReceiptRepo
    spokenIntent: str
    findingId: str
    blastRadius: ReceiptBlast
    patch: ReceiptPatch
    model: ReceiptModel
    prune: ReceiptPrune
    verifyHint: Literal["Verify the Prune signature at https://www.withprune.com/verify"] = (
        "Verify the Prune signature at https://www.withprune.com/verify"
    )


class FeatureMetrics(BaseModel):
    calls: int = 0
    cacheHits: int = 0


class PruneMetrics(BaseModel):
    analysisId: str | None = None
    calls: int = 0
    cacheHits: int = 0
    routedCalls: int = 0
    shieldBlocks: int = 0
    tokensSaved: int = 0
    costWithPruneUsd: float = 0.0
    costWithoutPruneUsd: float = 0.0
    savedUsd: float = 0.0
    byFeature: dict[str, FeatureMetrics] = Field(default_factory=dict)
    last: list[PruneCallReceipt] = Field(default_factory=list)


# ---- Endpoint request/response models (spec section 5) ----


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail


class SponsorStatusMap(BaseModel):
    graphify: SponsorHealth
    argosx: SponsorHealth
    gnani: SponsorHealth
    prune: SponsorHealth


class HealthResponse(BaseModel):
    ok: bool
    demoMode: bool
    sponsors: SponsorStatusMap


class AnalyzeRequest(BaseModel):
    repoUrl: str
    liveUrl: str | None = None


class AnalyzeAccepted(BaseModel):
    analysisId: str


class AnalysisStatusResponse(BaseModel):
    status: AnalysisState
    progress: float = Field(..., ge=0.0, le=1.0)
    error: str | None = None


class NarrateRequest(BaseModel):
    findingId: str
    lang: Lang = "en-IN"
    cache: Literal["default", "off"] = "default"


class SttResponse(BaseModel):
    transcript: str
    detectedLanguage: str | None = None


class TtsRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=600)
    lang: Lang = "en-IN"
    voice: str | None = None


class TurnRequest(BaseModel):
    transcript: str = Field(..., min_length=1, max_length=1000)
    focusFindingId: str | None = None
    lang: Lang = "en-IN"
    cache: Literal["default", "off"] = "default"


class PatchRequest(BaseModel):
    findingId: str
    instruction: str | None = None


class PatchBundleResponse(BaseModel):
    patch: PatchProposal
    receipt: IntentReceipt


class ArgosScanRequest(BaseModel):
    url: str
    mode: Literal["deep", "hygiene"] = "hygiene"


class ArgosScanResponse(BaseModel):
    cycleId: str | None = None
    status: str = "completed"
    imported: int = 0


class DemoFixtureResponse(BaseModel):
    analysisId: str
