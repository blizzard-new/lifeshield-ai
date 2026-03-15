from __future__ import annotations

from typing import Any

from app.services.agent_base import AgentContext, AgentResult, BaseAgent


def _normalize_result(result: AgentResult | dict[str, Any], enabled_default: bool) -> AgentResult:
    data = result.get("data", {}) if isinstance(result, dict) else {}
    if not isinstance(data, dict):
        data = {}

    enabled = bool(result.get("enabled", enabled_default)) if isinstance(result, dict) else enabled_default
    ok = bool(result.get("ok", True)) if isinstance(result, dict) else True
    evidence_text = str(result.get("evidence_text", "")).strip() if isinstance(result, dict) else ""

    data.setdefault("enabled", enabled)
    return {
        "enabled": enabled,
        "ok": ok,
        "evidence_text": evidence_text,
        "data": data,
    }


class AgentRegistry:
    def __init__(self) -> None:
        self._agents: list[BaseAgent] = []

    def register(self, agent: BaseAgent) -> None:
        self._agents = [item for item in self._agents if item.name != agent.name]
        self._agents.append(agent)

    def list_enabled(self, config: Any) -> list[BaseAgent]:
        ordered = sorted(self._agents, key=lambda item: item.order)
        return [agent for agent in ordered if agent.is_enabled(config)]

    def list_all(self) -> list[BaseAgent]:
        return sorted(self._agents, key=lambda item: item.order)

    def run_all(self, payload: Any, context: AgentContext) -> dict[str, AgentResult]:
        config = context.get("config")
        results: dict[str, AgentResult] = {}

        for agent in self.list_all():
            enabled = bool(config is not None and agent.is_enabled(config))
            if not enabled:
                results[agent.name] = {
                    "enabled": False,
                    "ok": True,
                    "evidence_text": "",
                    "data": {"enabled": False},
                }
                continue

            try:
                raw_result = agent.run(payload, context)
                results[agent.name] = _normalize_result(raw_result, enabled_default=True)
            except Exception as exc:
                results[agent.name] = {
                    "enabled": True,
                    "ok": False,
                    "evidence_text": "",
                    "data": {
                        "enabled": True,
                        "error": f"{agent.name}_failed:{exc.__class__.__name__}",
                    },
                }
        return results
