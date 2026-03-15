from __future__ import annotations

from app.agents.verifier.evidence_chain import build_evidence_chain
from app.agents.verifier.schemas import Claim, EvidenceItem


def test_build_evidence_chain_supporting_for_risk_claim() -> None:
    claim = Claim(id="claim_1", text="請立刻匯款，否則帳戶凍結", type="transfer_request", confidence=0.9)
    evidence = EvidenceItem(
        source="npa165",
        url="https://165.npa.gov.tw",
        title="165 反詐騙",
        excerpt="警方提醒：要求先匯款是常見詐騙手法。",
        relevance_score=0.9,
        credibility_score=0.0,
        credibility_reasons=[],
        retrieved_at="2026-02-27T00:00:00+00:00",
    )

    chains = build_evidence_chain([claim], {"claim_1": [evidence]})
    assert len(chains) == 1
    assert len(chains[0].supporting) == 1
    assert chains[0].supporting[0].credibility_score > 0.5


def test_build_evidence_chain_contradicting_for_non_risk_claim() -> None:
    claim = Claim(id="claim_2", text="這則訊息看起來很安全", type="statement", confidence=0.7)
    evidence = EvidenceItem(
        source="cofacts",
        url="https://cofacts.tw/article/demo",
        title="查核結果",
        excerpt="此內容為詐騙訊息，請勿點擊連結。",
        relevance_score=0.8,
        credibility_score=0.0,
        credibility_reasons=[],
        retrieved_at="2026-02-27T00:00:00+00:00",
    )

    chains = build_evidence_chain([claim], {"claim_2": [evidence]})
    assert len(chains[0].contradicting) == 1
    assert len(chains[0].supporting) == 0


def test_build_evidence_chain_empty() -> None:
    claim = Claim(id="claim_3", text="一般描述", type="statement", confidence=0.4)
    chains = build_evidence_chain([claim], {"claim_3": []})
    assert len(chains) == 1
    assert len(chains[0].supporting) == 0
    assert len(chains[0].contradicting) == 0
    assert len(chains[0].unknown) == 0
