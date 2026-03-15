from __future__ import annotations

from app.agents.verifier.agent import VerifierAgent
from app.agents.verifier.decision_log import append_log
from app.agents.verifier.schemas import DecisionLogEntry, EvidenceItem


class _FakeRetriever:
    def retrieve_for_claim(
        self,
        claim_text: str,
        k: int = 5,
        decision_log: list[DecisionLogEntry] | None = None,
    ) -> list[EvidenceItem]:
        append_log(
            decision_log,
            stage="fake_retriever",
            event="fake_retriever_called",
            message="Fake retriever invoked.",
            source="fake",
            detail={"claim_text": claim_text, "k": k},
        )
        return [
            EvidenceItem(
                source="npa165",
                url="https://165.npa.gov.tw",
                title="165 反詐騙",
                excerpt="警方提醒：先匯款、保證獲利多為詐騙。",
                relevance_score=0.85,
                credibility_score=0.9,
                credibility_reasons=["official_source"],
                retrieved_at="2026-02-27T00:00:00+00:00",
            ),
            EvidenceItem(
                source="cofacts",
                url="https://cofacts.tw/article/1",
                title="Cofacts",
                excerpt="查核顯示此訊息涉及常見投資詐騙話術。",
                relevance_score=0.8,
                credibility_score=0.84,
                credibility_reasons=["community_fact_check"],
                retrieved_at="2026-02-27T00:00:00+00:00",
            ),
        ]


def test_verifier_agent_run_with_evidence() -> None:
    agent = VerifierAgent(retriever=_FakeRetriever())
    output = agent.run("保證獲利，先匯款啟用帳戶", locale="zh-TW")

    assert output.claims
    assert output.evidence_chain
    assert output.verdict.label in {"suspicious", "scam", "safe", "unknown"}
    assert 0.0 <= output.verdict.confidence <= 1.0
    assert len(output.decision_log) >= 8
    assert output.raw_sources_summary.total_evidence >= 1
    assert all(hasattr(entry, "event") for entry in output.decision_log)


def test_verifier_agent_empty_input() -> None:
    agent = VerifierAgent(retriever=_FakeRetriever())
    output = agent.run("")

    assert output.verdict.label == "unknown"
    assert output.claims == []
    assert len(output.decision_log) >= 8
