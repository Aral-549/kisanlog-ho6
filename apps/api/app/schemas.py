"""Pydantic v2 contracts for PS1 Voice Crop-Health Log (spec section 9)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, computed_field, field_validator

FieldName = Literal[
    "crop",
    "sowing_date",
    "growth_stage",
    "symptom",
    "area_affected",
    "since_when",
]

AreaUnit = Literal[
    "acre",
    "hectare",
    "bigha",
    "decimal",
    "guntha",
    "katha",
    "percent",
    "fraction",
    "unknown",
]

DurationUnit = Literal["day", "week", "month", "unknown"]
DatePrecision = Literal["day", "week", "month", "relative", "unknown"]
GrowthStage = Literal[
    "nursery",
    "seedling",
    "tillering",
    "vegetative",
    "flowering",
    "grain_filling",
    "maturity",
    "unknown",
]
ReportStatus = Literal["draft", "readback", "confirmed", "logged"]
DialogState = Literal["IDLE", "COLLECTING", "READBACK", "CONFIRMING", "ESCALATED", "LOGGED"]
SttPath = Literal["stream", "rest", "text", "fixture"]
TurnIntent = Literal[
    "describe",
    "confirm",
    "correct",
    "deny_all",
    "add_info",
    "ask_treatment",
    "repeat",
    "other",
]
EscalationLevel = Literal["none", "watch", "escalate"]
DecidedBySource = Literal["rules", "llm", "guard", "bedrock"]


class AreaValue(BaseModel):
    amount: float | None = None
    unit: AreaUnit = "unknown"
    share_of_plot: float | None = None
    scope_words: list[str] = Field(default_factory=list)


class DurationValue(BaseModel):
    amount: float | None = None
    unit: DurationUnit = "unknown"
    approx: bool = False


class DateValue(BaseModel):
    iso: str | None = None
    precision: DatePrecision = "unknown"


class FieldValue[T](BaseModel):
    value: T | None = None
    raw: str | None = None
    display: str | None = None
    confidence: float = 0.0
    sourceTurnId: str | None = None
    missing: bool = True
    lowConfidence: bool = False
    verifyReason: str | None = None


class HistoryEntry(BaseModel):
    at: str
    turnId: str
    field: FieldName
    old: Any = None
    new: Any = None


class MatchedRule(BaseModel):
    ruleId: str
    sourceIds: list[str] = Field(default_factory=list)
    evidence: str


class EscalationDecision(BaseModel):
    escalate: bool = False
    level: EscalationLevel = "none"
    decidedBy: list[DecidedBySource] = Field(default_factory=list)
    matchedRules: list[MatchedRule] = Field(default_factory=list)
    llmConfidence: float | None = None
    farmerMessage: str = ""
    flagged: bool = False
    evaluatedAt: str = ""


class FieldReport(BaseModel):
    reportId: str
    sessionId: str
    farmerRef: str
    block: str | None = None
    language: str = "hi-IN"
    crop: FieldValue[str] = Field(default_factory=FieldValue)
    sowing_date: FieldValue[DateValue] = Field(default_factory=FieldValue)
    growth_stage: FieldValue[GrowthStage] = Field(default_factory=FieldValue)
    symptom: FieldValue[str] = Field(default_factory=FieldValue)
    area_affected: FieldValue[AreaValue] = Field(default_factory=FieldValue)
    since_when: FieldValue[DurationValue] = Field(default_factory=FieldValue)
    status: ReportStatus = "draft"
    escalation: EscalationDecision = Field(default_factory=EscalationDecision)
    history: list[HistoryEntry] = Field(default_factory=list)
    createdAt: str
    updatedAt: str


class VoiceSegmentRef(BaseModel):
    segmentId: str
    text: str


class VoiceTurn(BaseModel):
    turnId: str
    sessionId: str
    index: int
    audioMs: int = 0
    sttPath: SttPath = "stream"
    transcriptRaw: str
    transcriptNormalized: str
    detectedLanguage: str | None = None
    segments: list[VoiceSegmentRef] = Field(default_factory=list)
    intent: TurnIntent | None = None
    snrDb: float | None = None
    sttConfidence: float | None = None
    createdAt: str


class CorrectionChange(BaseModel):
    changed: bool = False
    value: Any = None
    raw: str | None = None


class CorrectionPatch(BaseModel):
    intent: Literal["confirm", "correct", "deny_all", "add_info", "ask_treatment", "repeat", "other"] = "other"
    changes: dict[FieldName, CorrectionChange] = Field(default_factory=dict)
    deniesOutbreakSign: bool = False
    clarifyQuestion: str | None = None


class SessionReply(BaseModel):
    replyId: str
    text: str
    lang: str
    guardrailBlocked: bool = False
    guardrailRule: str | None = None


class SessionView(BaseModel):
    sessionId: str
    state: DialogState = "IDLE"
    report: FieldReport
    lastTurn: VoiceTurn | None = None
    reply: SessionReply
    changedFields: list[FieldName] = Field(default_factory=list)
    lastAskedField: FieldName | None = None
    questionsAsked: int = 0
    processingMs: int = 0  # server time for this turn (extract + escalation + reply); judge view

    @computed_field  # type: ignore[prop-decorator]
    @property
    def shakyFields(self) -> list[FieldName]:
        """Doubtful values the read-back asked the farmer to double-check (UI highlights them)."""
        from app.shaky import shaky_fields

        return shaky_fields(self.report)


class SyntheticFarmer(BaseModel):
    id: str
    language: str
    utterance: str
    followUps: list[str] = Field(default_factory=list)
    noise: Literal["none", "wind", "outdoor"] = "none"
    expected: dict[FieldName, Any] = Field(default_factory=dict)
    expectedEscalation: bool
    note: str | None = None


class TextTurnRequest(BaseModel):
    requestId: str | None = Field(default=None, max_length=100)
    sessionId: str | None = None
    text: str = Field(..., min_length=1, max_length=1000)
    lang: str = "hi-IN"


class SessionResetRequest(BaseModel):
    sessionId: str | None = None
    lang: str = "hi-IN"
    block: str | None = Field(default=None, pattern=r"^SYN-BLOCK-[A-C]$")


class DemoFarmerRequest(BaseModel):
    block: str = Field(pattern=r"^SYN-BLOCK-[A-C]$")
    lang: str = Field(default="hi-IN", max_length=20)
    turns: list[str] = Field(min_length=1, max_length=4)

    @field_validator("turns")
    @classmethod
    def _turn_length(cls, v: list[str]) -> list[str]:
        if any(not t.strip() or len(t) > 1000 for t in v):
            raise ValueError("each turn needs 1-1000 characters")
        return v


class OutbreakCluster(BaseModel):
    clusterId: str
    block: str
    symptomKey: str
    farmerRefs: list[str]
    reportIds: list[str]
    firstAt: str
    lastAt: str


class CaseReceipt(BaseModel):
    caseNo: str
    text: str
    replyId: str
    lang: str
    escalated: bool


class LlmCallMetric(BaseModel):
    provider: str
    feature: str
    model: str | None = None
    cacheHit: bool = False
    tokensSaved: int = 0
    at: str


class MetricsResponse(BaseModel):
    calls: int = 0
    cacheHits: int = 0
    tokensSaved: int = 0
    byProvider: dict[str, int] = Field(default_factory=dict)
    last: list[LlmCallMetric] = Field(default_factory=list)


class HealthResponse(BaseModel):
    ok: bool = True
    demoMode: bool = False
    gnaniConfigured: bool = False
    pruneConfigured: bool = False
    awsBedrockEnabled: bool = False
    awsSessionValid: bool = False
    streamingAvailable: bool = True
    temporaryStorage: bool = False
