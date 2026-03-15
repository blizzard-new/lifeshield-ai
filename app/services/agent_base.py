from __future__ import annotations

from typing import Any, TypedDict


class AgentResult(TypedDict):
    enabled: bool
    ok: bool
    evidence_text: str
    data: dict[str, Any]


class AgentContext(TypedDict, total=False):
    text: str
    ocr_text: str
    urls: list[str]
    entities: dict[str, list[str]]
    signals: dict[str, Any]
    config: Any
    source: str
    memory_store: Any


class BaseAgent:
    name: str
    feature_flag: str | None
    order: int

    def __init__(self, name: str, feature_flag: str | None, order: int) -> None:
        self.name = name
        self.feature_flag = feature_flag
        self.order = order

    def is_enabled(self, config: Any) -> bool:
        if self.feature_flag is None:
            return True
        return bool(getattr(config, self.feature_flag, False))

    def run(self, payload: Any, context: AgentContext) -> AgentResult:
        raise NotImplementedError
