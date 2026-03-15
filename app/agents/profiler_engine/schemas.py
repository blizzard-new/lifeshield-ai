from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


PatternType = Literal["keyword", "regex", "url_feature", "conversation_feature", "entity_feature"]
PatternSeverity = Literal["low", "medium", "high", "critical"]
RuleLabel = Literal["safe", "suspicious", "scam", "unknown"]
LogLevel = Literal["info", "warning", "error"]


class PatternSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    type: PatternType
    category: str
    severity: PatternSeverity = "medium"
    weight: float = Field(default=10.0, ge=0.0, le=100.0)
    enabled: bool = True
    examples: list[str] = Field(default_factory=list)
    mitigation: str = ""
    references: list[str] = Field(default_factory=list)

    keywords: list[str] = Field(default_factory=list)
    regex: str | None = None
    regex_flags: str = "i"
    feature_key: str | None = None
    op: str = "eq"
    value: Any = None


class PatternHit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pattern_id: str
    name: str
    type: PatternType
    category: str
    severity: PatternSeverity
    weight: float = Field(default=0.0, ge=0.0, le=100.0)
    matched: bool = False
    score: float = Field(default=0.0, ge=0.0, le=100.0)
    snippet: str = ""
    detail: dict[str, Any] = Field(default_factory=dict)


class FeatureCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str
    op: str = "eq"
    value: Any = None


class RuleCondition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    any_pattern_ids: list[str] = Field(default_factory=list)
    all_pattern_ids: list[str] = Field(default_factory=list)
    exclude_pattern_ids: list[str] = Field(default_factory=list)
    min_total_pattern_score: float = Field(default=0.0, ge=0.0, le=1000.0)
    min_pattern_hit_count: int = Field(default=0, ge=0)
    required_categories: list[str] = Field(default_factory=list)
    feature_thresholds: list[FeatureCheck] = Field(default_factory=list)


class RuleAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    risk_score_delta: float = Field(default=0.0, ge=-100.0, le=100.0)
    labels: list[RuleLabel] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    recommended_actions: list[str] = Field(default_factory=list)


class RuleSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    priority: int = 100
    enabled: bool = True
    cooldown_sec: int = Field(default=0, ge=0)
    exclusive_group: str | None = None
    override: bool = False
    conditions: RuleCondition = Field(default_factory=RuleCondition)
    action: RuleAction = Field(default_factory=RuleAction)
    tags: list[str] = Field(default_factory=list)


class RuleExecution(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule_id: str
    rule_name: str
    priority: int
    triggered: bool = False
    applied: bool = False
    cooldown_active: bool = False
    exclusive_skipped: bool = False
    override_locked: bool = False
    risk_score_delta: float = 0.0
    labels: list[RuleLabel] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    timestamp: str = ""
    detail: dict[str, Any] = Field(default_factory=dict)


class BehaviorMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    message_count_window: int = Field(default=0, ge=0)
    repeat_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    link_count_window: int = Field(default=0, ge=0)
    transfer_otp_count_window: int = Field(default=0, ge=0)
    escalation_delta: float = 0.0
    decay_delta: float = 0.0
    risk_delta: float = 0.0
    history_size: int = Field(default=0, ge=0)
    last_seen_at: str = ""


class ProfilerSignals(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pattern_hits: list[PatternHit] = Field(default_factory=list)
    feature_values: dict[str, Any] = Field(default_factory=dict)
    pattern_score_total: float = Field(default=0.0, ge=0.0, le=1000.0)
    behavior: BehaviorMetrics | None = None
    source_signals: dict[str, Any] = Field(default_factory=dict)
    llm_used: bool = False
    embedding_anomaly: dict[str, Any] | None = None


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


class ProfilerOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    signals: ProfilerSignals = Field(default_factory=ProfilerSignals)
    rules_fired: list[RuleExecution] = Field(default_factory=list)
    risk_score: float = Field(default=0.0, ge=0.0, le=100.0)
    risk_label: RuleLabel = "unknown"
    reasons: list[str] = Field(default_factory=list)
    recommended_actions: list[str] = Field(default_factory=list)
    decision_log: list[DecisionLogEntry] = Field(default_factory=list)
    llm_analysis: str | None = None
    embedding_anomaly: dict[str, Any] | None = None
    version: str = "profiler-v1"
