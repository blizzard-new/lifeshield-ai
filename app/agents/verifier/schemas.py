from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


VerifierLabel = Literal["safe", "suspicious", "scam", "unknown"]
LogLevel = Literal["info", "warning", "error"]


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    text: str = Field(..., min_length=1)
    type: str = Field(default="statement")
    entities: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)


class EvidenceItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str
    url: str = ""
    title: str | None = None
    excerpt: str = ""
    relevance_score: float = Field(default=0.0, ge=0.0, le=1.0)
    credibility_score: float = Field(default=0.0, ge=0.0, le=1.0)
    credibility_reasons: list[str] = Field(default_factory=list)
    retrieved_at: str = ""


class EvidenceChain(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str
    supporting: list[EvidenceItem] = Field(default_factory=list)
    contradicting: list[EvidenceItem] = Field(default_factory=list)
    unknown: list[EvidenceItem] = Field(default_factory=list)


class VerifierVerdict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: VerifierLabel = "unknown"
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


class EvidenceHighlight(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str
    url: str = ""
    excerpt: str = ""
    relevance_score: float = Field(default=0.0, ge=0.0, le=1.0)
    credibility_score: float = Field(default=0.0, ge=0.0, le=1.0)


class ReasoningStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str
    claim_text: str
    summary: str
    supporting_count: int = Field(default=0, ge=0)
    contradicting_count: int = Field(default=0, ge=0)
    unknown_count: int = Field(default=0, ge=0)
    top_supporting: list[EvidenceHighlight] = Field(default_factory=list)
    top_contradicting: list[EvidenceHighlight] = Field(default_factory=list)


class DecisionLogEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step: int = Field(..., ge=1)
    stage: str
    event: str
    source: str | None = None
    level: LogLevel = "info"
    timestamp: str
    message: str = ""
    detail: dict[str, Any] = Field(default_factory=dict)


class RawSourcesSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_hits: dict[str, int] = Field(default_factory=dict)
    claim_hits: dict[str, int] = Field(default_factory=dict)
    total_evidence: int = Field(default=0, ge=0)


class VerifierOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claims: list[Claim] = Field(default_factory=list)
    evidence_chain: list[EvidenceChain] = Field(default_factory=list)
    verdict: VerifierVerdict = Field(default_factory=VerifierVerdict)
    reasons: list[str] = Field(default_factory=list)
    reasoning_steps: list[ReasoningStep] = Field(default_factory=list)
    decision_log: list[DecisionLogEntry] = Field(default_factory=list)
    raw_sources_summary: RawSourcesSummary = Field(default_factory=RawSourcesSummary)
