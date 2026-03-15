from __future__ import annotations

from app.agents.verifier.schemas import RawSourcesSummary, VerifierOutput, VerifierVerdict
from app.api.routes.verifier import VerifierRequest, run_verifier, verify
from app.services.agent_router import AgentRouter


def _mock_result() -> VerifierOutput:
    return VerifierOutput(
        claims=[],
        evidence_chain=[],
        verdict=VerifierVerdict(label="unknown", confidence=0.33),
        reasons=["mocked"],
        reasoning_steps=[],
        decision_log=[],
        raw_sources_summary=RawSourcesSummary(source_hits={}, claim_hits={}, total_evidence=0),
    )


def test_verifier_run_endpoint(monkeypatch) -> None:
    monkeypatch.setattr(AgentRouter, "route_named", lambda self, route, text, locale="zh-TW": _mock_result())
    result = run_verifier(VerifierRequest(text="測試文字", locale="zh-TW"))
    assert result.verdict.label == "unknown"
    assert result.reasons == ["mocked"]


def test_verifier_verify_endpoint(monkeypatch) -> None:
    monkeypatch.setattr(AgentRouter, "route_named", lambda self, route, text, locale="zh-TW": _mock_result())
    result = verify(VerifierRequest(text="測試文字", locale="zh-TW"))
    assert result.verdict.label == "unknown"
