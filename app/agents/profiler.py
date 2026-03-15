from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.agents.base import AgentContext as LegacyAgentContext
from app.agents.memory_store import get_memory_store
from app.agents.profiler_engine.behavior_store import BehaviorStore
from app.agents.profiler_engine.llm_reasoner import profiler_llm_reason
from app.agents.profiler_engine.pattern_loader import PatternRepository
from app.agents.profiler_engine.pattern_matcher import match_patterns
from app.agents.profiler_engine.rule_engine import RuleCooldownStore, evaluate_rules
from app.agents.profiler_engine.schemas import (
    BehaviorMetrics,
    DecisionLogEntry,
    ProfilerOutput,
    ProfilerSignals,
)
from app.core.config import get_settings
from app.ml.anomaly_detector import get_embedding_anomaly_detector


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clamp_score(value: float) -> float:
    return max(0.0, min(100.0, float(value)))


def _clip(text: str, limit: int = 220) -> str:
    value = " ".join((text or "").split())
    if len(value) <= limit:
        return value
    return value[: max(1, limit - 3)] + "..."


def _to_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    return {}


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return default


class ProfilerAgent:
    name = "agent4_profiler"

    def __init__(
        self,
        *,
        repository: PatternRepository | None = None,
        behavior_store: BehaviorStore | None = None,
        cooldown_store: RuleCooldownStore | None = None,
    ) -> None:
        settings = get_settings()
        self.settings = settings
        self.repository = repository or PatternRepository(
            pattern_path=settings.resolved_profiler_pattern_path,
            rule_path=settings.resolved_profiler_rule_path,
            hot_reload=settings.resolved_profiler_hot_reload,
        )
        self.behavior_store = behavior_store or BehaviorStore(
            path=settings.resolved_profiler_behavior_path,
            window_sec=settings.resolved_profiler_behavior_window_sec,
            decay_window_sec=settings.resolved_profiler_decay_window_sec,
        )
        self.cooldown_store = cooldown_store or RuleCooldownStore()

    def run_structured(
        self,
        *,
        text: str,
        url: str | None = None,
        locale: str = "zh-TW",
        user_id: str | None = None,
        session_id: str | None = None,
        context: dict[str, Any] | None = None,
        sentinel: dict[str, Any] | None = None,
        tracker: dict[str, Any] | None = None,
        verifier: dict[str, Any] | None = None,
    ) -> ProfilerOutput:
        decision_log: list[DecisionLogEntry] = []

        def log(
            *,
            stage: str,
            event: str,
            message: str,
            source: str | None = None,
            level: str = "info",
            detail: dict[str, Any] | None = None,
        ) -> None:
            decision_log.append(
                DecisionLogEntry(
                    step=len(decision_log) + 1,
                    stage=stage,
                    event=event,
                    source=source,
                    level=level,  # type: ignore[arg-type]
                    timestamp=_now_iso(),
                    message=message,
                    detail=detail or {},
                )
            )

        query = (text or "").strip()
        source_signals = {
            "sentinel": _to_dict(sentinel),
            "tracker": _to_dict(tracker),
            "verifier": _to_dict(verifier),
        }
        extra_context = _to_dict(context)
        merged_context = {**source_signals, **extra_context}

        log(
            stage="profiler",
            event="input_received",
            message="Profiler request received.",
            source="profiler",
            detail={
                "text_len": len(query),
                "locale": locale,
                "user_id": bool((user_id or "").strip()),
                "session_id": bool((session_id or "").strip()),
            },
        )

        if not self.settings.resolved_feature_profiler:
            log(
                stage="profiler",
                event="feature_disabled",
                message="Profiler feature flag is disabled.",
                source="profiler",
                level="warning",
            )
            return ProfilerOutput(
                signals=ProfilerSignals(source_signals=source_signals),
                risk_score=0.0,
                risk_label="unknown",
                reasons=["Profiler is disabled by feature flag."],
                recommended_actions=[],
                decision_log=decision_log,
                version="profiler-v1",
            )

        if not query:
            log(
                stage="profiler",
                event="input_empty",
                message="No input text provided to profiler.",
                source="profiler",
                level="warning",
            )
            return ProfilerOutput(
                signals=ProfilerSignals(source_signals=source_signals),
                risk_score=0.0,
                risk_label="unknown",
                reasons=["No input text was provided."],
                recommended_actions=[],
                decision_log=decision_log,
                version="profiler-v1",
            )

        embedding_anomaly: dict[str, Any] | None = None
        try:
            embedding_anomaly = get_embedding_anomaly_detector().detect(query, logger=log)
        except Exception as exc:
            embedding_anomaly = {
                "available": False,
                "predicted_cluster": "unknown",
                "anomaly_score": 0.0,
                "similarities": {"normal": 0.0, "scam": 0.0},
                "model_id": "",
                "notes": f"{exc.__class__.__name__}: {exc}",
            }
            log(
                stage="embedding_anomaly",
                event="embedding_anomaly_exception",
                message="Embedding anomaly detector raised an exception; fallback returned.",
                source="embedding_anomaly",
                level="error",
                detail={"error": f"{exc.__class__.__name__}: {exc}"},
            )

        patterns, pattern_version = self.repository.get_patterns()
        rules, rule_version = self.repository.get_rules()
        log(
            stage="profiler",
            event="config_loaded",
            message="Pattern DB and rule set loaded.",
            source="pattern_loader",
            detail={
                "pattern_count": len(patterns),
                "rule_count": len(rules),
                "pattern_version": pattern_version,
                "rule_version": rule_version,
            },
        )

        pattern_hits, matcher_meta = match_patterns(
            patterns=patterns,
            text=query,
            url=url,
            context=merged_context,
        )
        feature_values = matcher_meta.get("feature_values", {}) if isinstance(matcher_meta, dict) else {}
        pattern_score_total = _safe_float(matcher_meta.get("pattern_score_total", 0.0), 0.0)
        log(
            stage="pattern_match",
            event="pattern_match_complete",
            message="Pattern matching completed.",
            source="pattern_matcher",
            detail={
                "hit_count": len(pattern_hits),
                "pattern_score_total": round(pattern_score_total, 4),
                "hit_patterns": [hit.pattern_id for hit in pattern_hits[:8]],
            },
        )

        base_score = self._base_score(
            pattern_score_total=pattern_score_total,
            sentinel=source_signals["sentinel"],
            verifier=source_signals["verifier"],
        )
        log(
            stage="profiler",
            event="base_score_computed",
            message="Base risk score computed from pattern/source signals.",
            source="profiler",
            detail={"base_score": round(base_score, 4)},
        )

        transfer_or_otp = int(
            _safe_float(_to_dict(feature_values.get("conv", {})).get("transfer_request_count", 0.0), 0.0) > 0
            or _safe_float(_to_dict(feature_values.get("conv", {})).get("otp_request_count", 0.0), 0.0) > 0
        )
        url_count = int(_safe_float(_to_dict(feature_values.get("url", {})).get("count", 0.0), 0.0))

        behavior_key = self._resolve_behavior_key(
            user_id=user_id,
            session_id=session_id,
            context=extra_context,
        )
        behavior = self.behavior_store.update(
            key=behavior_key,
            text=query,
            url_count=url_count,
            transfer_or_otp_flag=transfer_or_otp,
        )
        log(
            stage="behavior",
            event="behavior_metrics_updated",
            message="Behavior analytics updated for identity key.",
            source="behavior_store",
            detail=behavior.model_dump(),
        )

        pre_rule_score = _clamp_score(base_score + behavior.risk_delta)
        rule_result = evaluate_rules(
            rules=rules,
            pattern_hits=pattern_hits,
            feature_values=feature_values,
            behavior_values=behavior.model_dump(),
            base_score=pre_rule_score,
            state_key=behavior_key,
            cooldown_store=self.cooldown_store,
        )
        log(
            stage="rules",
            event="rule_engine_complete",
            message="Rule engine evaluation completed.",
            source="rule_engine",
            detail={
                "pre_rule_score": round(pre_rule_score, 4),
                "post_rule_score": round(rule_result.risk_score, 4),
                "risk_label": rule_result.risk_label,
                "rules_triggered": [row.rule_id for row in rule_result.rules_fired if row.triggered],
            },
        )

        llm_analysis = profiler_llm_reason(
            text=query,
            context={
                "features": feature_values,
                "rules_fired": [row.model_dump() for row in rule_result.rules_fired if row.triggered],
                "risk_score": rule_result.risk_score,
                "risk_label": rule_result.risk_label,
            },
            enabled=self.settings.resolved_feature_profiler_llm,
        )
        if llm_analysis:
            log(
                stage="llm",
                event="llm_reasoning_used",
                message="LLM reasoning was used as supplementary explanation.",
                source="llm_reasoner",
                detail={"analysis_preview": _clip(llm_analysis, 160)},
            )
        else:
            log(
                stage="llm",
                event="llm_reasoning_skipped",
                message="LLM reasoning is disabled or unavailable; rules-only fallback applied.",
                source="llm_reasoner",
                level="warning",
            )

        reasons = list(rule_result.reasons)
        if not reasons and pattern_hits:
            reasons = [f"Detected risky patterns: {', '.join(hit.pattern_id for hit in pattern_hits[:4])}."]
        if llm_analysis:
            reasons.append(f"LLM context hint: {_clip(llm_analysis, 200)}")
        reasons = self._dedupe_keep_order(reasons)[:10]

        recommended_actions = self._dedupe_keep_order(
            [
                *rule_result.recommended_actions,
                "Stop and verify requests through official channels.",
                "Do not transfer funds or share OTP/password.",
                "Collect evidence and call 165/110 if needed.",
            ]
        )[:8]

        if self.settings.resolved_feature_memory:
            should_write = (
                rule_result.risk_label in {"scam", "suspicious"}
                or float(rule_result.risk_score) >= 55.0
                or len(pattern_hits) >= 2
                or any(row.triggered for row in rule_result.rules_fired)
            )
            log(
                stage="memory",
                event="memory_write_decision",
                message="Evaluated profiler memory write policy.",
                source="memory",
                detail={
                    "should_write": bool(should_write),
                    "risk_label": rule_result.risk_label,
                    "risk_score": round(float(rule_result.risk_score), 4),
                    "pattern_hit_count": len(pattern_hits),
                },
            )
            if should_write:
                metadata = {
                    "source": "profiler",
                    "risk_label": rule_result.risk_label,
                    "score": round(float(rule_result.risk_score), 4),
                    "entities": _to_dict(feature_values.get("entity", {})),
                    "tags": ["profiler", rule_result.risk_label, f"rules:{len(rule_result.rules_fired)}"],
                    "references": [],
                    "key_signals_summary": "; ".join(reasons[:3])[:220],
                }
                if url:
                    metadata["domain"] = url
                try:
                    upsert_result = get_memory_store().add_case(
                        text=query,
                        metadata=metadata,
                        item_type="scam_case" if rule_result.risk_label in {"scam", "suspicious"} else "evidence",
                        user_id=user_id,
                        session_id=session_id,
                    )
                    log(
                        stage="memory",
                        event="memory_write_success",
                        message="Profiler result persisted into memory.",
                        source="memory",
                        detail={
                            "item_id": upsert_result.item.id,
                            "case_id": upsert_result.item.case_id,
                            "version": upsert_result.item.version,
                            "backend": upsert_result.backend,
                            "reason": upsert_result.reason,
                        },
                    )
                except Exception as exc:
                    log(
                        stage="memory",
                        event="memory_write_failed",
                        message="Profiler memory write failed; continue without crash.",
                        source="memory",
                        level="warning",
                        detail={"error": f"{exc.__class__.__name__}: {exc}"},
                    )
        else:
            log(
                stage="memory",
                event="memory_skip_feature_disabled",
                message="Memory write skipped because feature is disabled.",
                source="memory",
                level="warning",
            )

        log(
            stage="profiler",
            event="output_ready",
            message="Profiler output assembled.",
            source="profiler",
            detail={
                "risk_score": rule_result.risk_score,
                "risk_label": rule_result.risk_label,
                "reasons_count": len(reasons),
                "actions_count": len(recommended_actions),
                "decision_steps": len(decision_log),
            },
        )

        return ProfilerOutput(
            signals=ProfilerSignals(
                pattern_hits=pattern_hits,
                feature_values=feature_values,
                pattern_score_total=round(pattern_score_total, 4),
                behavior=behavior,
                source_signals=source_signals,
                llm_used=bool(llm_analysis),
                embedding_anomaly=embedding_anomaly,
            ),
            rules_fired=rule_result.rules_fired,
            risk_score=round(rule_result.risk_score, 4),
            risk_label=rule_result.risk_label,
            reasons=reasons,
            recommended_actions=recommended_actions,
            decision_log=decision_log,
            llm_analysis=llm_analysis,
            embedding_anomaly=embedding_anomaly,
            version=f"profiler-v1|patterns={pattern_version}|rules={rule_version}",
        )

    # backward compatibility for legacy pipeline in app/services/router.py
    def run(self, context: LegacyAgentContext) -> None:
        output = self.run_structured(
            text=context.text,
            url=context.url,
            user_id=context.metadata.get("user_id") if isinstance(context.metadata, dict) else None,
            session_id=context.metadata.get("session_id") if isinstance(context.metadata, dict) else None,
            context={"legacy_metadata": context.metadata or {}},
        )

        context.reason_candidates.extend([reason for reason in output.reasons[:4] if reason not in context.reason_candidates])
        context.key_evidence.extend([reason for reason in output.reasons[:3] if reason not in context.key_evidence])
        context.recommended_actions.extend(
            [action for action in output.recommended_actions[:3] if action not in context.recommended_actions]
        )
        context.sources.append("agent://profiler-engine-v2")
        if isinstance(context.metadata, dict):
            context.metadata["profiler_risk_score"] = str(int(round(output.risk_score)))
            context.metadata["profiler_risk_label"] = output.risk_label

    def _base_score(
        self,
        *,
        pattern_score_total: float,
        sentinel: dict[str, Any],
        verifier: dict[str, Any],
    ) -> float:
        base = min(60.0, max(0.0, pattern_score_total))
        sentinel_conf = _safe_float(sentinel.get("confidence", 0.0), 0.0)
        verifier_verdict = _to_dict(verifier.get("verdict", {}))
        verifier_conf = _safe_float(verifier_verdict.get("confidence", 0.0), 0.0)
        verifier_label = str(verifier_verdict.get("label", "unknown")).strip().lower()
        base = max(base, sentinel_conf * 100.0 * 0.7)
        if verifier_label in {"scam", "suspicious"}:
            base = max(base, verifier_conf * 100.0)
        if verifier_label == "safe":
            base = min(base, 45.0)
        return _clamp_score(base)

    def _resolve_behavior_key(
        self,
        *,
        user_id: str | None,
        session_id: str | None,
        context: dict[str, Any],
    ) -> str:
        for candidate in (
            user_id,
            session_id,
            context.get("session_key"),
            context.get("session_id"),
            context.get("user_id"),
        ):
            value = str(candidate or "").strip()
            if value:
                return value
        return "anon"

    def _dedupe_keep_order(self, rows: list[str]) -> list[str]:
        output: list[str] = []
        seen: set[str] = set()
        for row in rows:
            value = str(row or "").strip()
            if not value or value in seen:
                continue
            seen.add(value)
            output.append(value)
        return output
