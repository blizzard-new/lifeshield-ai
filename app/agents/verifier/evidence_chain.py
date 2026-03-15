from __future__ import annotations

from urllib.parse import urlparse

from app.agents.tracker.credibility import score_source
from app.agents.verifier.schemas import Claim, EvidenceChain, EvidenceItem

_RISK_HINTS = (
    "詐騙",
    "诈骗",
    "匯款",
    "转账",
    "轉帳",
    "otp",
    "驗證碼",
    "验证码",
    "釣魚",
    "钓鱼",
    "保證獲利",
    "保证获利",
    "165",
)
_SAFE_HINTS = (
    "查無不實",
    "非詐騙",
    "不是詐騙",
    "內容正確",
    "可信",
    "official clarification",
)


def _normalized(text: str) -> str:
    return (text or "").strip().lower()


def _contains_any(text: str, words: tuple[str, ...]) -> bool:
    lowered = _normalized(text)
    return any(word.lower() in lowered for word in words)


def _claim_is_risk(claim: Claim) -> bool:
    if claim.type in {"transfer_request", "link_click_request", "credential_request", "urgency_pressure", "guaranteed_profit"}:
        return True
    return _contains_any(claim.text, _RISK_HINTS)


def _domain(url: str) -> str:
    host = (urlparse(url or "").netloc or "").lower().strip()
    if host.startswith("www."):
        return host[4:]
    return host


def _apply_credibility(item: EvidenceItem) -> EvidenceItem:
    domain = _domain(item.url)
    if domain:
        raw_score, reasons = score_source(domain=domain, url=item.url, snippet=item.excerpt, signals=None)
        normalized_score = max(0.0, min(1.0, float(raw_score) / 100.0))
        merged_reasons = list(dict.fromkeys([*item.credibility_reasons, *reasons]))
        return item.model_copy(
            update={
                "credibility_score": max(item.credibility_score, normalized_score),
                "credibility_reasons": merged_reasons[:8],
            }
        )

    source_defaults = {
        "npa165": (0.96, ["official_police_dataset"]),
        "cofacts": (0.84, ["cofacts_community_review"]),
        "cofacts_hf_fallback_stub": (0.72, ["cofacts_dataset_fallback"]),
        "local_rag_fact_check": (0.70, ["local_fact_check_index"]),
        "local_rag_keyword": (0.65, ["local_keyword_index"]),
    }
    score, reasons = source_defaults.get(item.source, (0.50, ["source_unknown"]))
    return item.model_copy(
        update={
            "credibility_score": max(item.credibility_score, score),
            "credibility_reasons": list(dict.fromkeys([*item.credibility_reasons, *reasons]))[:8],
        }
    )


def _classify_stance(claim: Claim, item: EvidenceItem) -> str:
    claim_risk = _claim_is_risk(claim)
    text_blob = " ".join(part for part in [item.title or "", item.excerpt or ""] if part).strip()
    source_is_anti_fraud = item.source in {"npa165", "cofacts", "cofacts_hf_fallback_stub", "local_rag_fact_check"}
    evidence_risk = _contains_any(text_blob, _RISK_HINTS)
    evidence_safe = _contains_any(text_blob, _SAFE_HINTS)
    explicit_refute = _contains_any(
        text_blob,
        (
            "這是詐騙",
            "这是诈骗",
            "假的",
            "假訊息",
            "假消息",
            "incorrect",
            "false claim",
        ),
    )

    if claim_risk:
        if source_is_anti_fraud and (evidence_risk or explicit_refute):
            return "supporting"
        if evidence_safe:
            return "contradicting"
        if evidence_risk:
            return "supporting"
        return "unknown"

    if source_is_anti_fraud and (evidence_risk or explicit_refute):
        return "contradicting"
    if evidence_safe:
        return "supporting"
    if evidence_risk:
        return "contradicting"
    return "unknown"


def build_evidence_chain(
    claims: list[Claim],
    retrieved_evidence: dict[str, list[EvidenceItem]],
) -> list[EvidenceChain]:
    chains: list[EvidenceChain] = []
    for claim in claims:
        items = retrieved_evidence.get(claim.id, [])
        supporting: list[EvidenceItem] = []
        contradicting: list[EvidenceItem] = []
        unknown: list[EvidenceItem] = []

        for item in items:
            enriched = _apply_credibility(item)
            stance = _classify_stance(claim, enriched)
            if stance == "supporting":
                supporting.append(enriched)
            elif stance == "contradicting":
                contradicting.append(enriched)
            else:
                unknown.append(enriched)

        def _sort_key(evidence: EvidenceItem) -> float:
            return evidence.relevance_score * evidence.credibility_score

        supporting.sort(key=_sort_key, reverse=True)
        contradicting.sort(key=_sort_key, reverse=True)
        unknown.sort(key=_sort_key, reverse=True)

        chains.append(
            EvidenceChain(
                claim_id=claim.id,
                supporting=supporting,
                contradicting=contradicting,
                unknown=unknown,
            )
        )
    return chains
