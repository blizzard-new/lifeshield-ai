from __future__ import annotations

from functools import lru_cache
from typing import Any

from app.agents.memory_engine.schemas import (
    MemoryDecisionLogEntry,
    MemoryItemType,
    MemoryMatch,
    MemorySearchResult,
    MemoryUpsertResult,
)
from app.agents.memory_engine.service import get_memory_service
from app.core.config import get_settings


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return default


class MemoryStore:
    """
    Backward-compatible facade for older callers.

    New code should use MemoryService directly, but legacy modules still call:
    - add_record(...)
    - query(...)
    """

    def __init__(self) -> None:
        self.settings = get_settings()
        self.service = get_memory_service()
        self.store_path = self.service.repository.path

    def add_case(
        self,
        *,
        text: str,
        metadata: dict[str, Any] | None = None,
        item_type: MemoryItemType = "scam_case",
        user_id: str | None = None,
        session_id: str | None = None,
        decision_log: list[MemoryDecisionLogEntry] | None = None,
    ) -> MemoryUpsertResult:
        return self.service.add_case(
            text=text,
            metadata=metadata,
            item_type=item_type,
            user_id=user_id,
            session_id=session_id,
            decision_log=decision_log,
        )

    def search(
        self,
        text: str,
        *,
        filters: dict[str, Any] | None = None,
        k: int | None = None,
        decision_log: list[MemoryDecisionLogEntry] | None = None,
    ) -> MemorySearchResult:
        return self.service.search(text, filters=filters, k=k, decision_log=decision_log)

    def explain_matches(self, matches: list[MemoryMatch]) -> str:
        return self.service.explain_matches(matches)

    def add_record(
        self,
        text: str,
        signals: dict[str, Any],
        risk_label: str,
        confidence: float,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        merged = dict(metadata or {})
        merged.setdefault("source", str(merged.get("source", "analyze_router")))
        merged.setdefault("risk_label", str(risk_label or "unknown"))
        merged.setdefault("score", round(max(0.0, min(1.0, confidence)) * 100.0, 2))
        merged.setdefault("key_signals_summary", self._build_signal_summary(signals))
        if "entities" not in merged and isinstance(signals.get("ner"), dict):
            merged["entities"] = signals.get("ner", {}).get("entities", {})

        result = self.add_case(
            text=text,
            metadata=merged,
            item_type="scam_case",
            user_id=str(merged.get("user_id", "")).strip() or None,
            session_id=str(merged.get("session_id", "")).strip() or None,
        )
        return result.item.id

    def query(
        self,
        text: str,
        top_k: int = 3,
        filters: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        result = self.search(text, filters=filters, k=top_k)
        matches: list[dict[str, Any]] = []
        for row in result.memory_hits:
            item = row.item
            matches.append(
                {
                    "record_id": item.id,
                    "risk_label": item.metadata.risk_label,
                    "similarity": round(float(row.similarity_score), 4),
                    "key_signals_summary": item.metadata.key_signals_summary,
                    "created_at": item.created_at,
                    "source": item.metadata.source,
                    "type": item.type,
                    "domain": item.metadata.domain,
                    "case_id": item.case_id,
                    "version": item.version,
                    "reasons": row.reasons,
                }
            )

        top_match = matches[0] if matches else None
        top_similarity = _safe_float(top_match.get("similarity", 0.0), 0.0) if top_match else 0.0
        return {
            "enabled": bool(self.settings.resolved_feature_memory),
            "backend": result.backend,
            "hit": bool(result.hit),
            "top_match": top_match,
            "similarity": round(float(result.top_similarity), 4),
            "matches": matches,
            "memory_hits": matches,
            "summary": result.summary,
            "threshold": round(float(self.settings.resolved_memory_sim_threshold), 4),
            "k": int(result.k),
            "top_similarity": round(top_similarity, 4),
            "decision_log": [row.model_dump() for row in result.decision_log],
        }

    def clear(self, *, clear_chroma: bool = True) -> None:
        self.service.reset_storage(clear_chroma=clear_chroma)

    def _build_signal_summary(self, signals: dict[str, Any]) -> str:
        classifier = signals.get("classifier", {}) if isinstance(signals.get("classifier"), dict) else {}
        label = str(classifier.get("label", "unknown")).strip()
        score = _safe_float(classifier.get("score", 0.0), 0.0)
        kws = classifier.get("matched_keywords", []) if isinstance(classifier.get("matched_keywords"), list) else []
        keyword_blob = ",".join(str(value).strip() for value in kws[:4] if str(value).strip())

        pieces = [f"classifier={label}:{int(round(score))}"]
        if keyword_blob:
            pieces.append(f"kw={keyword_blob}")

        memory = signals.get("memory", {}) if isinstance(signals.get("memory"), dict) else {}
        if bool(memory.get("hit", False)):
            pieces.append("memory_hit=1")
        return "; ".join(pieces)[:220]


@lru_cache
def get_memory_store() -> MemoryStore:
    return MemoryStore()

