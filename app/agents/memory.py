from __future__ import annotations

from app.agents.base import AgentContext
from app.agents.memory_store import get_memory_store
from app.core.config import get_settings


class MemoryAgent:
    name = "agent5_memory"

    def __init__(self) -> None:
        settings = get_settings()
        self.enabled = settings.resolved_feature_memory
        self.store = get_memory_store() if self.enabled else None
        self.available = self.store is not None

    def run(self, context: AgentContext) -> None:
        if self.store is None:
            context.memory_hit = False
            context.memory_top_match = None
            return

        try:
            filters: dict[str, str] = {}
            user_id = str(context.metadata.get("user_id", "")).strip() if isinstance(context.metadata, dict) else ""
            session_id = str(context.metadata.get("session_id", "")).strip() if isinstance(context.metadata, dict) else ""
            if user_id:
                filters["user_id"] = user_id
            if session_id:
                filters["session_id"] = session_id

            query_result = self.store.query(
                context.text,
                top_k=max(1, get_settings().resolved_memory_top_k),
                filters=filters or None,
            )
            top_match = query_result.get("top_match") if isinstance(query_result.get("top_match"), dict) else None
            hit = bool(query_result.get("hit", False))

            context.memory_hit = hit
            if hit and top_match:
                similarity = float(top_match.get("similarity", 0.0) or 0.0)
                context.memory_top_match = {
                    "id": str(top_match.get("record_id", "")),
                    "similarity": similarity,
                    "summary": str(top_match.get("key_signals_summary", "")),
                }
                context.reason_candidates.append(
                    f"Memory variant hit (sim={similarity:.2f})"
                )
            else:
                context.memory_top_match = None

            settings = get_settings()
            if settings.resolved_feature_memory_autosave and context.risk_score >= 80:
                self.store.add_record(
                    text=context.text,
                    signals={
                        "classifier": {
                            "label": context.risk_type,
                            "score": int(context.risk_score),
                        }
                    },
                    risk_label=context.risk_type,
                    confidence=max(0.0, min(1.0, context.risk_score / 100.0)),
                    metadata={
                        "source": "legacy_memory_agent",
                        "url": context.url or "",
                        "user_id": user_id,
                        "session_id": session_id,
                    },
                )
        except Exception:
            context.memory_hit = False
            context.memory_top_match = None
