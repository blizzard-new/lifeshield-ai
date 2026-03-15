"""FastAPI endpoint for ProfilerAgent."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field, HttpUrl

from app.agents.profiler import ProfilerAgent
from app.agents.profiler_engine.schemas import DecisionLogEntry, ProfilerOutput, ProfilerSignals

router = APIRouter(tags=["profiler"])


class ProfilerRequest(BaseModel):
    text: str = Field(..., min_length=1)
    url: HttpUrl | None = None
    locale: str = "zh-TW"
    user_id: str | None = None
    session_id: str | None = None
    context: dict[str, Any] = Field(default_factory=dict)
    sentinel: dict[str, Any] = Field(default_factory=dict)
    tracker: dict[str, Any] = Field(default_factory=dict)
    verifier: dict[str, Any] = Field(default_factory=dict)


@router.post("/api/profiler/run", response_model=ProfilerOutput)
def run_profiler(payload: ProfilerRequest) -> ProfilerOutput:
    try:
        agent = ProfilerAgent()
        return agent.run_structured(
            text=payload.text,
            url=str(payload.url) if payload.url else None,
            locale=payload.locale,
            user_id=payload.user_id,
            session_id=payload.session_id,
            context=payload.context,
            sentinel=payload.sentinel,
            tracker=payload.tracker,
            verifier=payload.verifier,
        )
    except Exception as exc:
        return ProfilerOutput(
            signals=ProfilerSignals(),
            risk_score=0.0,
            risk_label="unknown",
            reasons=["Profiler failed unexpectedly; returned fallback output."],
            recommended_actions=[],
            decision_log=[
                DecisionLogEntry(
                    step=1,
                    stage="profiler_api",
                    event="profiler_route_exception",
                    source="api",
                    level="error",
                    timestamp=datetime.now(timezone.utc).isoformat(),
                    message="Profiler route caught exception and returned fallback output.",
                    detail={"error": f"{exc.__class__.__name__}: {exc}"},
                )
            ],
        )
