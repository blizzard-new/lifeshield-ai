from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from app.agents.profiler_engine.schemas import PatternHit, RuleExecution, RuleLabel, RuleSpec


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return default


def _get_path(data: dict[str, Any], path: str) -> Any:
    node: Any = data
    for key in path.split("."):
        if not isinstance(node, dict):
            return None
        node = node.get(key)
    return node


def _compare(left: Any, op: str, right: Any) -> bool:
    if op == "eq":
        return left == right
    if op == "ne":
        return left != right
    if op in {">", ">=", "<", "<="}:
        try:
            lf = float(left)
            rf = float(right)
        except Exception:
            return False
        if op == ">":
            return lf > rf
        if op == ">=":
            return lf >= rf
        if op == "<":
            return lf < rf
        return lf <= rf
    if op == "contains":
        if isinstance(left, (list, tuple, set)):
            return right in left
        return str(right).lower() in str(left).lower()
    return False


def _clamp_score(value: float) -> float:
    return max(0.0, min(100.0, value))


def _label_from_score(score: float) -> RuleLabel:
    if score >= 70:
        return "scam"
    if score >= 25:
        return "suspicious"
    if score >= 5:
        return "safe"
    return "unknown"


class RuleCooldownStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._seen: dict[str, float] = {}

    def is_cooldown(self, state_key: str, rule_id: str, cooldown_sec: int, now_ts: float) -> bool:
        if cooldown_sec <= 0:
            return False
        key = f"{state_key}:{rule_id}"
        with self._lock:
            last_ts = self._seen.get(key, 0.0)
            return (now_ts - last_ts) < float(cooldown_sec)

    def stamp(self, state_key: str, rule_id: str, now_ts: float) -> None:
        key = f"{state_key}:{rule_id}"
        with self._lock:
            self._seen[key] = now_ts


@dataclass
class RuleEvalResult:
    risk_score: float
    risk_label: RuleLabel
    reasons: list[str]
    recommended_actions: list[str]
    rules_fired: list[RuleExecution]


def evaluate_rules(
    *,
    rules: list[RuleSpec],
    pattern_hits: list[PatternHit],
    feature_values: dict[str, Any],
    behavior_values: dict[str, Any],
    base_score: float,
    state_key: str,
    cooldown_store: RuleCooldownStore,
    now_ts: float | None = None,
) -> RuleEvalResult:
    timestamp = _now_iso()
    ts = float(now_ts if now_ts is not None else time.time())

    matched_pattern_ids = {hit.pattern_id for hit in pattern_hits if hit.matched}
    matched_categories = {hit.category for hit in pattern_hits if hit.matched}
    total_pattern_score = sum(hit.score for hit in pattern_hits if hit.matched)
    payload_for_check = {"features": feature_values, "behavior": behavior_values}

    score = _clamp_score(_safe_float(base_score))
    label_votes: list[RuleLabel] = []
    reasons: list[str] = []
    actions: list[str] = []
    executions: list[RuleExecution] = []

    blocked_groups: set[str] = set()
    override_locked = False

    ordered_rules = sorted(rules, key=lambda item: item.priority, reverse=True)
    for rule in ordered_rules:
        detail: dict[str, Any] = {}
        execution = RuleExecution(
            rule_id=rule.id,
            rule_name=rule.name,
            priority=rule.priority,
            timestamp=timestamp,
            detail=detail,
        )

        if not rule.enabled:
            detail["skip_reason"] = "rule_disabled"
            executions.append(execution)
            continue

        if rule.exclusive_group and rule.exclusive_group in blocked_groups:
            execution.exclusive_skipped = True
            detail["skip_reason"] = "exclusive_group_blocked"
            executions.append(execution)
            continue

        if cooldown_store.is_cooldown(state_key, rule.id, rule.cooldown_sec, ts):
            execution.cooldown_active = True
            detail["skip_reason"] = "cooldown_active"
            executions.append(execution)
            continue

        cond = rule.conditions
        pass_any = (not cond.any_pattern_ids) or any(pid in matched_pattern_ids for pid in cond.any_pattern_ids)
        pass_all = (not cond.all_pattern_ids) or all(pid in matched_pattern_ids for pid in cond.all_pattern_ids)
        pass_exclude = not any(pid in matched_pattern_ids for pid in cond.exclude_pattern_ids)
        pass_min_score = total_pattern_score >= cond.min_total_pattern_score
        pass_min_hits = len(matched_pattern_ids) >= cond.min_pattern_hit_count
        pass_categories = (not cond.required_categories) or all(cat in matched_categories for cat in cond.required_categories)

        pass_feature_checks = True
        failed_feature_checks: list[dict[str, Any]] = []
        for check in cond.feature_thresholds:
            left = _get_path(payload_for_check, check.path)
            ok = _compare(left, check.op, check.value)
            if not ok:
                pass_feature_checks = False
                failed_feature_checks.append(
                    {"path": check.path, "op": check.op, "value": check.value, "actual": left}
                )

        triggered = all(
            [
                pass_any,
                pass_all,
                pass_exclude,
                pass_min_score,
                pass_min_hits,
                pass_categories,
                pass_feature_checks,
            ]
        )
        execution.triggered = triggered
        detail["checks"] = {
            "pass_any": pass_any,
            "pass_all": pass_all,
            "pass_exclude": pass_exclude,
            "pass_min_score": pass_min_score,
            "pass_min_hits": pass_min_hits,
            "pass_categories": pass_categories,
            "pass_feature_checks": pass_feature_checks,
            "failed_feature_checks": failed_feature_checks,
        }
        if not triggered:
            executions.append(execution)
            continue

        if override_locked and not rule.override:
            execution.override_locked = True
            detail["skip_reason"] = "override_locked"
            executions.append(execution)
            continue

        delta = _safe_float(rule.action.risk_score_delta)
        score = _clamp_score(score + delta)
        execution.applied = True
        execution.risk_score_delta = round(delta, 4)
        execution.labels = list(rule.action.labels)
        execution.reasons = list(rule.action.reasons)

        if execution.labels:
            label_votes.extend(execution.labels)
        for reason in execution.reasons:
            if reason and reason not in reasons:
                reasons.append(reason)
        for action in rule.action.recommended_actions:
            value = str(action).strip()
            if value and value not in actions:
                actions.append(value)

        if rule.exclusive_group:
            blocked_groups.add(rule.exclusive_group)
        if rule.override:
            override_locked = True
        cooldown_store.stamp(state_key=state_key, rule_id=rule.id, now_ts=ts)
        executions.append(execution)

    label: RuleLabel
    if label_votes:
        priority = {"unknown": 0, "safe": 1, "suspicious": 2, "scam": 3}
        label = max(label_votes, key=lambda row: priority.get(row, 0))
    else:
        label = _label_from_score(score)

    return RuleEvalResult(
        risk_score=round(score, 4),
        risk_label=label,
        reasons=reasons[:8],
        recommended_actions=actions[:8],
        rules_fired=executions,
    )
