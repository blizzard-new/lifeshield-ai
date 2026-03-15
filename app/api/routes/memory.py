from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.agents.memory_store import get_memory_store
from app.agents.memory_engine.schemas import (
    MemoryDecisionLogEntry,
    MemoryItem,
    MemorySearchResult,
    MemoryUpsertResult,
)
from app.core.config import get_settings
from app.models.schemas import MemorySearchItem

router = APIRouter(tags=["memory"])


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class MemoryAddRequest(BaseModel):
    text: str = Field(..., min_length=1)
    type: str = "scam_case"
    metadata: dict[str, Any] = Field(default_factory=dict)
    user_id: str | None = None
    session_id: str | None = None


class MemorySearchRequest(BaseModel):
    text: str = Field(..., min_length=1)
    filters: dict[str, Any] = Field(default_factory=dict)
    k: int = Field(default=5, ge=1, le=50)


def _fallback_item(text: str = "[fallback]") -> MemoryItem:
    return MemoryItem(
        id="fallback",
        created_at="1970-01-01T00:00:00+00:00",
        type="evidence",
        text=text,
        metadata={"source": "memory_api_fallback", "risk_label": "unknown"},
        text_hash="",
        case_id="fallback",
        version=1,
    )


@router.post("/api/memory/add", response_model=MemoryUpsertResult)
def add_memory(payload: MemoryAddRequest) -> MemoryUpsertResult:
    decision_log: list[MemoryDecisionLogEntry] = []
    try:
        item_type = payload.type if payload.type in {"scam_case", "user_event", "evidence", "url", "message"} else "evidence"
        result = get_memory_store().add_case(
            text=payload.text,
            metadata=payload.metadata,
            item_type=item_type,  # type: ignore[arg-type]
            user_id=payload.user_id,
            session_id=payload.session_id,
            decision_log=decision_log,
        )
        return result
    except Exception as exc:
        return MemoryUpsertResult(
            item=_fallback_item(payload.text[:120]),
            created=False,
            reason="memory_add_failed",
            backend="keyword",
            decision_log=[
                *decision_log,
                MemoryDecisionLogEntry(
                    step=len(decision_log) + 1,
                    stage="memory_api",
                    event="memory_add_exception",
                    level="error",
                    timestamp=_now_iso(),
                    message="Memory add endpoint returned fallback output.",
                    detail={"error": f"{exc.__class__.__name__}: {exc}"},
                ),
            ],
        )


@router.post("/api/memory/search", response_model=MemorySearchResult)
def search_memory_post(payload: MemorySearchRequest) -> MemorySearchResult:
    decision_log: list[MemoryDecisionLogEntry] = []
    try:
        return get_memory_store().search(
            payload.text,
            filters=payload.filters,
            k=payload.k,
            decision_log=decision_log,
        )
    except Exception as exc:
        return MemorySearchResult(
            backend="keyword",
            memory_hits=[],
            summary="Memory search failed; fallback output returned.",
            k=payload.k,
            hit=False,
            top_similarity=0.0,
            decision_log=[
                *decision_log,
                MemoryDecisionLogEntry(
                    step=len(decision_log) + 1,
                    stage="memory_api",
                    event="memory_search_exception",
                    level="error",
                    timestamp=_now_iso(),
                    message="Memory search endpoint returned fallback output.",
                    detail={"error": f"{exc.__class__.__name__}: {exc}"},
                ),
            ],
        )


@router.get("/memory/search", response_model=list[MemorySearchItem])
def search_memory(
    q: str = Query(..., min_length=1, description="Query text for similar incidents"),
) -> list[MemorySearchItem]:
    settings = get_settings()
    if not settings.resolved_feature_memory:
        return []

    memory_store = get_memory_store()
    matches = memory_store.query(q, top_k=settings.resolved_memory_top_k).get("matches", [])
    return [
        MemorySearchItem(
            id=str(item.get("record_id", "")),
            similarity=float(item.get("similarity", 0.0) or 0.0),
            summary=str(item.get("key_signals_summary", "")),
        )
        for item in matches
    ]
