from __future__ import annotations

from typing import Any
from time import perf_counter

from fastapi import APIRouter

from app.core.explainer import explain_decision
from app.core.pipeline import analyze_pipeline
from app.core.structured_logger import log_event
from app.models.schemas import AnalyzeRequest

router = APIRouter(tags=["analysis"])


@router.post("/analyze")
async def analyze(payload: AnalyzeRequest) -> dict[str, Any]:
    started = perf_counter()
    result = await analyze_pipeline(payload)
    result["explanation"] = explain_decision(result)

    agents = result.get("agents", {}) if isinstance(result.get("agents"), dict) else {}
    sentinel_agent = agents.get("sentinel", {}) if isinstance(agents.get("sentinel"), dict) else {}
    profiler_agent = agents.get("profiler", {}) if isinstance(agents.get("profiler"), dict) else {}
    verifier_agent = agents.get("verifier", {}) if isinstance(agents.get("verifier"), dict) else {}
    verifier_verdict = verifier_agent.get("verdict", {}) if isinstance(verifier_agent.get("verdict"), dict) else {}
    tracker_agent = agents.get("tracker", {}) if isinstance(agents.get("tracker"), dict) else {}
    agent_summary = {
        "sentinel_risk": str(sentinel_agent.get("risk_level", "")),
        "profiler_score": float(profiler_agent.get("risk_score", 0.0) or 0.0),
        "verifier_label": str(verifier_verdict.get("label", "")),
        "tracker_score": float(tracker_agent.get("overall_score", 0.0) or 0.0),
    }
    log_event(
        "analyze_decision",
        latency_ms=round((perf_counter() - started) * 1000.0, 3),
        decision_score=float(result.get("risk_score", result.get("confidence", 0.0)) or 0.0),
        risk_level=str(result.get("risk_level", "")),
        risk_type=str(result.get("risk_type", result.get("risk_label", ""))),
        agent_results=agent_summary,
    )
    return result
