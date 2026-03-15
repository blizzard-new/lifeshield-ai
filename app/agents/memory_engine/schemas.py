from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


MemoryItemType = Literal["scam_case", "user_event", "evidence", "url", "message"]
MemoryBackendName = Literal["chroma", "tfidf", "keyword"]
LogLevel = Literal["info", "warning", "error"]


class MemoryDecisionLogEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step: int = Field(..., ge=1)
    stage: str
    event: str
    level: LogLevel = "info"
    message: str = ""
    timestamp: str
    detail: dict[str, Any] = Field(default_factory=dict)


class MemoryMetadata(BaseModel):
    model_config = ConfigDict(extra="allow")

    source: str = ""
    domain: str = ""
    risk_label: str = "unknown"
    score: float = 0.0
    entities: dict[str, Any] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)
    references: list[str] = Field(default_factory=list)
    key_signals_summary: str = ""


class MemoryItem(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str
    created_at: str
    type: MemoryItemType
    text: str = Field(..., min_length=1)
    metadata: MemoryMetadata = Field(default_factory=MemoryMetadata)
    user_id: str | None = None
    session_id: str | None = None
    text_hash: str = ""
    case_id: str = ""
    version: int = Field(default=1, ge=1)
    expires_at: str | None = None


class MemoryMatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item: MemoryItem
    similarity_score: float = Field(..., ge=0.0, le=1.0)
    reasons: list[str] = Field(default_factory=list)


class MemoryUpsertResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item: MemoryItem
    created: bool = True
    reason: str = ""
    backend: MemoryBackendName = "keyword"
    decision_log: list[MemoryDecisionLogEntry] = Field(default_factory=list)


class MemorySearchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    backend: MemoryBackendName = "keyword"
    memory_hits: list[MemoryMatch] = Field(default_factory=list)
    summary: str = ""
    k: int = Field(default=5, ge=1, le=50)
    hit: bool = False
    top_similarity: float = Field(default=0.0, ge=0.0, le=1.0)
    decision_log: list[MemoryDecisionLogEntry] = Field(default_factory=list)

