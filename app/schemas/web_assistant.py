from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, HttpUrl


RiskLevel = Literal["low", "medium", "high"]
RiskType = Literal["scam", "investment", "job", "shopping", "unknown"]
SignalType = Literal["keyword", "url", "pattern", "ocr", "factcheck"]


class AnalyzeTextRequest(BaseModel):
    text: str = Field(..., min_length=1)


class AnalyzeUrlRequest(BaseModel):
    url: HttpUrl


class PageMeta(BaseModel):
    platform: str | None = None
    source: str = "extension"
    extra: dict[str, Any] = Field(default_factory=dict)


class AnalyzePageRequest(BaseModel):
    url: HttpUrl
    title: str | None = None
    selected_text: str | None = None
    visible_text: str | None = None
    meta: PageMeta = Field(default_factory=PageMeta)


class AnalyzeImageRequest(BaseModel):
    image_base64: str = Field(..., min_length=8)


class NormalizedSignal(BaseModel):
    type: SignalType
    label: str
    score: float = Field(..., ge=0.0, le=1.0)
    evidence: str = ""


class SimilarCase(BaseModel):
    title: str
    pattern: str = ""
    snippet: str
    advice: str = ""
    source: Literal["memory", "retrieval"] = "memory"


class SafetyCoachReply(BaseModel):
    safe_reply_examples: list[str] = Field(default_factory=list)
    next_actions: list[str] = Field(default_factory=list)


class WebAssistantResponse(BaseModel):
    ok: bool = True
    risk_score: float = Field(0.0, ge=0.0, le=1.0)
    risk_level: RiskLevel = "low"
    risk_type: RiskType = "unknown"
    summary: str = ""
    signals: list[NormalizedSignal] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)
    similar_cases: list[SimilarCase] = Field(default_factory=list)
    safety_coach: SafetyCoachReply = Field(default_factory=SafetyCoachReply)
    warning_checklist: list[str] = Field(default_factory=list)
    raw: dict[str, Any] = Field(default_factory=dict)
