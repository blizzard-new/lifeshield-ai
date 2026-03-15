from __future__ import annotations

from app.agents.profiler_engine.rule_engine import RuleCooldownStore, evaluate_rules
from app.agents.profiler_engine.schemas import PatternHit, RuleAction, RuleCondition, RuleSpec


def _hit(pattern_id: str = "a") -> PatternHit:
    return PatternHit(
        pattern_id=pattern_id,
        name=pattern_id,
        type="keyword",
        category="risk",
        severity="high",
        weight=10.0,
        matched=True,
        score=10.0,
        snippet="x",
    )


def test_rule_engine_priority_and_override() -> None:
    rules = [
        RuleSpec(
            id="high",
            name="high",
            priority=200,
            override=True,
            exclusive_group="g1",
            conditions=RuleCondition(any_pattern_ids=["a"]),
            action=RuleAction(risk_score_delta=20, labels=["scam"], reasons=["high"]),
        ),
        RuleSpec(
            id="low",
            name="low",
            priority=100,
            exclusive_group="g1",
            conditions=RuleCondition(any_pattern_ids=["a"]),
            action=RuleAction(risk_score_delta=10, labels=["suspicious"], reasons=["low"]),
        ),
        RuleSpec(
            id="after_override",
            name="after_override",
            priority=90,
            conditions=RuleCondition(any_pattern_ids=["a"]),
            action=RuleAction(risk_score_delta=8, labels=["suspicious"], reasons=["after"]),
        ),
    ]

    result = evaluate_rules(
        rules=rules,
        pattern_hits=[_hit()],
        feature_values={},
        behavior_values={},
        base_score=0.0,
        state_key="s1",
        cooldown_store=RuleCooldownStore(),
        now_ts=1000.0,
    )

    assert result.risk_score == 20.0
    assert result.risk_label == "scam"
    row_by_id = {row.rule_id: row for row in result.rules_fired}
    assert row_by_id["high"].applied is True
    assert row_by_id["low"].exclusive_skipped is True
    assert row_by_id["after_override"].override_locked is True


def test_rule_engine_cooldown() -> None:
    cooldown = RuleCooldownStore()
    rule = RuleSpec(
        id="cool",
        name="cool",
        priority=100,
        cooldown_sec=60,
        conditions=RuleCondition(any_pattern_ids=["a"]),
        action=RuleAction(risk_score_delta=15, labels=["suspicious"], reasons=["trigger"]),
    )

    first = evaluate_rules(
        rules=[rule],
        pattern_hits=[_hit()],
        feature_values={},
        behavior_values={},
        base_score=0.0,
        state_key="same",
        cooldown_store=cooldown,
        now_ts=1000.0,
    )
    second = evaluate_rules(
        rules=[rule],
        pattern_hits=[_hit()],
        feature_values={},
        behavior_values={},
        base_score=0.0,
        state_key="same",
        cooldown_store=cooldown,
        now_ts=1010.0,
    )

    assert first.risk_score == 15.0
    assert second.risk_score == 0.0
    assert any(row.cooldown_active for row in second.rules_fired)
