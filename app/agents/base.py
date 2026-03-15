from dataclasses import dataclass, field
from typing import Protocol

from app.models.schemas import RiskType


@dataclass
class AgentContext:
    text: str
    url: str | None
    risk_type: RiskType
    risk_score: int
    reason_candidates: list[str] = field(default_factory=list)
    key_evidence: list[str] = field(default_factory=list)
    recommended_actions: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    metadata: dict[str, str] = field(default_factory=dict)
    memory_hit: bool = False
    memory_top_match: dict[str, str | float] | None = None


class Agent(Protocol):
    name: str

    def run(self, context: AgentContext) -> None:
        ...
