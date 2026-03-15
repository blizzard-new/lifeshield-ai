from __future__ import annotations

import json
from pathlib import Path

from app.agents.profiler import ProfilerAgent
from app.agents.profiler_engine.behavior_store import BehaviorStore
from app.agents.profiler_engine.pattern_loader import PatternRepository
from app.agents.profiler_engine.rule_engine import RuleCooldownStore


def _write_files(tmp_path: Path) -> tuple[Path, Path]:
    pattern_path = tmp_path / "patterns.json"
    rule_path = tmp_path / "rules.json"
    pattern_path.write_text(
        json.dumps(
            {
                "version": "p-test",
                "patterns": [
                    {
                        "id": "kw_profit",
                        "name": "profit",
                        "type": "keyword",
                        "category": "investment",
                        "severity": "high",
                        "weight": 20,
                        "keywords": ["保證獲利"],
                        "examples": [],
                        "mitigation": "",
                        "references": [],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rule_path.write_text(
        json.dumps(
            {
                "version": "r-test",
                "rules": [
                    {
                        "id": "r1",
                        "name": "rule1",
                        "priority": 100,
                        "cooldown_sec": 0,
                        "override": False,
                        "conditions": {"any_pattern_ids": ["kw_profit"]},
                        "action": {
                            "risk_score_delta": 30,
                            "labels": ["suspicious"],
                            "reasons": ["profit pattern hit"],
                            "recommended_actions": ["do not transfer"],
                        },
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return pattern_path, rule_path


def test_profiler_agent_run_structured(tmp_path: Path) -> None:
    pattern_path, rule_path = _write_files(tmp_path)
    repository = PatternRepository(pattern_path=pattern_path, rule_path=rule_path, hot_reload=True)
    behavior_store = BehaviorStore(path=tmp_path / "behavior.json")
    agent = ProfilerAgent(
        repository=repository,
        behavior_store=behavior_store,
        cooldown_store=RuleCooldownStore(),
    )

    output = agent.run_structured(
        text="這個投資群保證獲利，現在入金。",
        session_id="s-test",
    )

    assert output.risk_score > 0
    assert output.risk_label in {"suspicious", "scam", "safe", "unknown"}
    assert output.rules_fired
    assert output.decision_log
    assert any("pattern_match" in row.stage for row in output.decision_log)
