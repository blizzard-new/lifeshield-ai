"""FastAPI endpoint for VerifierAgent."""
from __future__ import annotations

from pydantic import BaseModel, Field
from fastapi import APIRouter

from app.agents.verifier.schemas import DecisionLogEntry, RawSourcesSummary, VerifierOutput, VerifierVerdict
from app.agents.verifier.decision_log import now_iso
from app.services.agent_router import AgentRouter

router = APIRouter(tags=["verifier"])


class VerifierRequest(BaseModel):
    text: str = Field(..., min_length=1)
    locale: str = "zh-TW"


def _run(payload: VerifierRequest) -> VerifierOutput:
    try:
        router_service = AgentRouter()
        result = router_service.route_named("verifier", text=payload.text, locale=payload.locale)
        if isinstance(result, VerifierOutput):
            return result
        return VerifierOutput.model_validate(result)
    except Exception as exc:
        return VerifierOutput(
            verdict=VerifierVerdict(label="unknown", confidence=0.0),
            reasons=["Verifier failed unexpectedly; returned safe fallback result."],
            decision_log=[
                DecisionLogEntry(
                    step=1,
                    stage="verifier_api",
                    event="verifier_route_exception",
                    source="api",
                    level="error",
                    timestamp=now_iso(),
                    message="Verifier route caught exception and returned fallback output.",
                    detail={"error": f"{exc.__class__.__name__}: {exc}"},
                )
            ],
            raw_sources_summary=RawSourcesSummary(),
        )


@router.post("/api/verifier/run", response_model=VerifierOutput)
def run_verifier(payload: VerifierRequest) -> VerifierOutput:
    return _run(payload)


@router.post("/api/verifier/verify", response_model=VerifierOutput)
def verify(payload: VerifierRequest) -> VerifierOutput:
    return _run(payload)
