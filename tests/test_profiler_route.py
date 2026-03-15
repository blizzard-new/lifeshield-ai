from __future__ import annotations

from app.agents.profiler import ProfilerAgent
from app.agents.profiler_engine.schemas import ProfilerOutput, ProfilerSignals
from app.api.routes.profiler import ProfilerRequest, run_profiler


def _mock_output() -> ProfilerOutput:
    return ProfilerOutput(
        signals=ProfilerSignals(),
        risk_score=12.0,
        risk_label="suspicious",
        reasons=["mocked"],
        recommended_actions=["mock action"],
        decision_log=[],
    )


def test_profiler_run_endpoint(monkeypatch) -> None:
    monkeypatch.setattr(ProfilerAgent, "run_structured", lambda self, **kwargs: _mock_output())
    result = run_profiler(ProfilerRequest(text="測試", session_id="s1"))
    assert result.risk_label == "suspicious"
    assert result.reasons == ["mocked"]
