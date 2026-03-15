from typing import Any, Literal

from pydantic import BaseModel, Field, HttpUrl

RiskType = Literal["fake_news", "scam", "phishing", "job", "investment", "social"]
RiskLevel = Literal["low", "medium", "high"]


class AnalyzeRequest(BaseModel):
    text: str = Field(default="", min_length=0, description="Input text to analyze")
    url: HttpUrl | None = Field(default=None, description="Optional related URL")
    source: Literal["text", "image"] = "text"
    image_base64: str | None = Field(default=None, description="Optional image bytes encoded with base64")
    user_id: str | None = Field(default=None, description="Optional user identifier for behavior analytics")
    session_id: str | None = Field(default=None, description="Optional session identifier")
    context: dict[str, Any] = Field(default_factory=dict, description="Optional extra context for downstream agents")


class AnalyzeResult(BaseModel):
    event_id: str = ""
    risk_label: RiskType
    confidence: float = Field(..., ge=0, le=1)
    risk_level: RiskLevel
    evidence: list[str] = Field(default_factory=list)
    actions: list[str] = Field(default_factory=list)
    signals: dict[str, Any] = Field(default_factory=dict)
    embedding_anomaly: dict[str, Any] | None = None


class MemorySearchItem(BaseModel):
    id: str
    similarity: float = Field(..., ge=0, le=1)
    summary: str


class BrowserAnalyzeRequest(BaseModel):
    url: HttpUrl
    page_text: str = Field(..., min_length=1)


class WebAnalyzeRequest(BaseModel):
    text: str = Field(..., min_length=1)
    url: HttpUrl | None = None


class LineWebhookEventMessage(BaseModel):
    text: str | None = None


class LineWebhookEvent(BaseModel):
    message: LineWebhookEventMessage | None = None


class LineWebhookRequest(BaseModel):
    message: str | None = None
    url: HttpUrl | None = None
    events: list[LineWebhookEvent] = Field(default_factory=list)


class LineWebhookResponse(BaseModel):
    summary_text: str
