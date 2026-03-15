from __future__ import annotations

from typing import Any, Callable

from app.agents.memory_store import get_memory_store
from app.agents.verifier.claim_extractor import extract_claims
from app.agents.verifier.decision_log import append_log
from app.agents.verifier.evidence_chain import build_evidence_chain
from app.agents.verifier.retriever import VerifierRetriever
from app.agents.verifier.schemas import (
    Claim,
    DecisionLogEntry,
    EvidenceChain,
    EvidenceHighlight,
    EvidenceItem,
    RawSourcesSummary,
    ReasoningStep,
    VerifierOutput,
    VerifierVerdict,
)
from app.core.config import get_settings


def _clip(text: str, limit: int = 200) -> str:
    value = " ".join((text or "").split())
    if len(value) <= limit:
        return value
    return value[: max(1, limit - 3)] + "..."


class VerifierAgent:
    def __init__(
        self,
        retriever: VerifierRetriever | None = None,
        claim_extractor_fn: Callable[[str], list[Claim]] = extract_claims,
    ) -> None:
        self.retriever = retriever or VerifierRetriever()
        self.claim_extractor_fn = claim_extractor_fn

    def run(self, text: str, locale: str = "zh-TW") -> VerifierOutput:
        query = (text or "").strip()
        decision_log: list[DecisionLogEntry] = []

        append_log(
            decision_log,
            stage="verifier",
            event="input_received",
            message="Verifier request received.",
            source="verifier",
            detail={"locale": locale, "text_len": len(query)},
        )
        if not query:
            append_log(
                decision_log,
                stage="verifier",
                event="input_empty",
                message="No input text was provided.",
                source="verifier",
                level="warning",
            )
            self._ensure_min_steps(decision_log)
            return VerifierOutput(
                claims=[],
                evidence_chain=[],
                verdict=VerifierVerdict(label="unknown", confidence=0.0),
                reasons=["No input text was provided."],
                reasoning_steps=[],
                decision_log=decision_log,
                raw_sources_summary=RawSourcesSummary(source_hits={}, claim_hits={}, total_evidence=0),
            )

        claims = self.claim_extractor_fn(query)
        if not claims:
            claims = [Claim(id="claim_1", text=_clip(query, 280), type="statement", entities=[], confidence=0.35)]
            append_log(
                decision_log,
                stage="claim_extractor",
                event="claim_extraction_fallback",
                message="Claim extraction returned empty; fallback to single statement claim.",
                source="claim_extractor",
                level="warning",
                detail={"fallback_claim_id": "claim_1"},
            )

        append_log(
            decision_log,
            stage="claim_extractor",
            event="claim_extraction_complete",
            message="Claim extraction completed.",
            source="claim_extractor",
            detail={
                "claim_count": len(claims),
                "claims": [{"id": claim.id, "type": claim.type, "text": _clip(claim.text, 120)} for claim in claims[:8]],
            },
        )

        retrieved_by_claim: dict[str, list[EvidenceItem]] = {}
        source_hits: dict[str, int] = {}
        claim_hits: dict[str, int] = {}

        for claim in claims:
            append_log(
                decision_log,
                stage="retriever",
                event="retrieve_claim_start",
                message="Start evidence retrieval for claim.",
                source="retriever",
                detail={"claim_id": claim.id, "claim_type": claim.type, "claim_text": _clip(claim.text, 140)},
            )
            before = len(decision_log)
            items = self.retriever.retrieve_for_claim(claim.text, k=6, decision_log=decision_log)
            retrieved_by_claim[claim.id] = items
            claim_hits[claim.id] = len(items)
            for item in items:
                source_hits[item.source] = source_hits.get(item.source, 0) + 1

            append_log(
                decision_log,
                stage="retriever",
                event="retrieve_claim_complete",
                message="Evidence retrieval for claim completed.",
                source="retriever",
                detail={
                    "claim_id": claim.id,
                    "evidence_count": len(items),
                    "sources": sorted({item.source for item in items}),
                    "retriever_log_delta": len(decision_log) - before,
                },
            )
            if not items:
                append_log(
                    decision_log,
                    stage="retriever",
                    event="retrieve_claim_no_evidence",
                    message="No evidence found for claim across all sources.",
                    source="retriever",
                    level="warning",
                    detail={"claim_id": claim.id},
                )

        chains = build_evidence_chain(claims=claims, retrieved_evidence=retrieved_by_claim)
        append_log(
            decision_log,
            stage="evidence_chain",
            event="evidence_chain_built",
            message="Evidence chain built for all claims.",
            source="evidence_chain",
            detail={
                "claim_count": len(chains),
                "chain_stats": [
                    {
                        "claim_id": chain.claim_id,
                        "supporting": len(chain.supporting),
                        "contradicting": len(chain.contradicting),
                        "unknown": len(chain.unknown),
                    }
                    for chain in chains
                ],
            },
        )

        reasoning_steps = self._build_reasoning_steps(claims, chains)
        append_log(
            decision_log,
            stage="verifier",
            event="reasoning_steps_compiled",
            message="Reasoning steps compiled.",
            source="verifier",
            detail={"reasoning_count": len(reasoning_steps)},
        )

        verdict, reasons, scoring_detail = self._compute_verdict(chains)
        append_log(
            decision_log,
            stage="verifier",
            event="verdict_scored",
            message="Final verifier verdict computed.",
            source="verifier",
            detail={"verdict": verdict.label, "confidence": verdict.confidence, **scoring_detail},
        )
        append_log(
            decision_log,
            stage="verifier",
            event="reasons_compiled",
            message="Verdict reasons assembled.",
            source="verifier",
            detail={"reason_count": len(reasons)},
        )

        raw_sources_summary = RawSourcesSummary(
            source_hits=source_hits,
            claim_hits=claim_hits,
            total_evidence=int(sum(source_hits.values())),
        )
        self._maybe_write_memory(
            query=query,
            claims=claims,
            chains=chains,
            verdict=verdict,
            raw_sources_summary=raw_sources_summary,
            reasons=reasons,
            decision_log=decision_log,
        )
        append_log(
            decision_log,
            stage="verifier",
            event="output_ready",
            message="Verifier output is ready.",
            source="verifier",
            detail={"total_steps": len(decision_log), "total_evidence": raw_sources_summary.total_evidence},
        )

        self._ensure_min_steps(decision_log)
        return VerifierOutput(
            claims=claims,
            evidence_chain=chains,
            verdict=verdict,
            reasons=reasons,
            reasoning_steps=reasoning_steps,
            decision_log=decision_log,
            raw_sources_summary=raw_sources_summary,
        )

    def _build_reasoning_steps(self, claims: list[Claim], chains: list[EvidenceChain]) -> list[ReasoningStep]:
        chain_by_claim = {chain.claim_id: chain for chain in chains}
        steps: list[ReasoningStep] = []

        for claim in claims:
            chain = chain_by_claim.get(claim.id)
            if chain is None:
                steps.append(
                    ReasoningStep(
                        claim_id=claim.id,
                        claim_text=claim.text,
                        summary="No evidence retrieved.",
                        supporting_count=0,
                        contradicting_count=0,
                        unknown_count=0,
                        top_supporting=[],
                        top_contradicting=[],
                    )
                )
                continue

            top_supporting = [
                EvidenceHighlight(
                    source=item.source,
                    url=item.url,
                    excerpt=_clip(item.excerpt, 120),
                    relevance_score=item.relevance_score,
                    credibility_score=item.credibility_score,
                )
                for item in chain.supporting[:2]
            ]
            top_contradicting = [
                EvidenceHighlight(
                    source=item.source,
                    url=item.url,
                    excerpt=_clip(item.excerpt, 120),
                    relevance_score=item.relevance_score,
                    credibility_score=item.credibility_score,
                )
                for item in chain.contradicting[:2]
            ]
            summary = (
                f"supporting={len(chain.supporting)}, "
                f"contradicting={len(chain.contradicting)}, "
                f"unknown={len(chain.unknown)}"
            )
            steps.append(
                ReasoningStep(
                    claim_id=claim.id,
                    claim_text=claim.text,
                    summary=summary,
                    supporting_count=len(chain.supporting),
                    contradicting_count=len(chain.contradicting),
                    unknown_count=len(chain.unknown),
                    top_supporting=top_supporting,
                    top_contradicting=top_contradicting,
                )
            )
        return steps

    def _compute_verdict(self, chains: list[EvidenceChain]) -> tuple[VerifierVerdict, list[str], dict[str, Any]]:
        support_score = 0.0
        contradict_score = 0.0
        unknown_score = 0.0
        support_sources: set[str] = set()
        contradict_sources: set[str] = set()

        for chain in chains:
            for item in chain.supporting:
                weighted = item.relevance_score * item.credibility_score
                support_score += weighted
                support_sources.add(item.source)
            for item in chain.contradicting:
                weighted = item.relevance_score * item.credibility_score
                contradict_score += weighted
                contradict_sources.add(item.source)
            for item in chain.unknown:
                unknown_score += item.relevance_score * item.credibility_score

        evidence_total = support_score + contradict_score + unknown_score
        source_diversity = len(support_sources.union(contradict_sources))

        label = "unknown"
        confidence = 0.0
        reasons: list[str] = []

        if evidence_total <= 0:
            label = "unknown"
            confidence = 0.2
            reasons.append("No strong evidence from Cofacts / 165 / local RAG.")
        elif support_score >= max(1.0, contradict_score * 1.2):
            if support_score >= 1.35 and source_diversity >= 2:
                label = "scam"
                confidence = min(0.99, 0.62 + min(0.30, support_score * 0.16) + min(0.07, source_diversity * 0.03))
            else:
                label = "suspicious"
                confidence = min(0.93, 0.50 + min(0.28, support_score * 0.14) + min(0.05, source_diversity * 0.02))
            reasons.append(
                f"Supporting evidence outweighs contradictions ({support_score:.2f} vs {contradict_score:.2f})."
            )
        elif contradict_score > support_score * 1.15 and contradict_score >= 0.75:
            label = "safe"
            confidence = min(0.94, 0.52 + min(0.30, contradict_score * 0.18))
            reasons.append(
                f"Contradicting evidence is stronger ({contradict_score:.2f} vs {support_score:.2f})."
            )
        else:
            label = "unknown"
            confidence = min(0.80, 0.38 + min(0.26, evidence_total * 0.10))
            reasons.append("Evidence is mixed and does not reach a high-confidence verdict.")

        if source_diversity > 0:
            reasons.append(f"Multi-source coverage: {source_diversity} source(s).")
        if label in {"scam", "suspicious"} and support_sources:
            reasons.append("Risk indicators matched anti-fraud references.")
        if label == "safe" and contradict_sources:
            reasons.append("Cross-source evidence does not confirm scam indicators.")

        scoring_detail = {
            "support_score": round(support_score, 4),
            "contradict_score": round(contradict_score, 4),
            "unknown_score": round(unknown_score, 4),
            "source_diversity": source_diversity,
            "evidence_total": round(evidence_total, 4),
        }
        return VerifierVerdict(label=label, confidence=round(confidence, 4)), reasons[:6], scoring_detail

    def _ensure_min_steps(self, decision_log: list[DecisionLogEntry], minimum: int = 8) -> None:
        while len(decision_log) < minimum:
            append_log(
                decision_log,
                stage="verifier",
                event="decision_log_padding",
                message="Padding decision log to maintain minimum audit length.",
                source="verifier",
            )

    def _maybe_write_memory(
        self,
        *,
        query: str,
        claims: list[Claim],
        chains: list[EvidenceChain],
        verdict: VerifierVerdict,
        raw_sources_summary: RawSourcesSummary,
        reasons: list[str],
        decision_log: list[DecisionLogEntry],
    ) -> None:
        settings = get_settings()
        if not settings.resolved_feature_memory:
            append_log(
                decision_log,
                stage="memory",
                event="memory_skip_feature_disabled",
                message="Skip memory write because memory feature is disabled.",
                source="memory",
                level="warning",
            )
            return

        evidence_sufficient = raw_sources_summary.total_evidence >= 3
        should_write = verdict.label != "safe" or evidence_sufficient
        append_log(
            decision_log,
            stage="memory",
            event="memory_write_decision",
            message="Evaluated verifier memory write policy.",
            source="memory",
            detail={
                "should_write": should_write,
                "verdict_label": verdict.label,
                "total_evidence": raw_sources_summary.total_evidence,
                "evidence_sufficient": evidence_sufficient,
            },
        )
        if not should_write:
            return

        references: list[str] = []
        for chain in chains:
            for bucket in (chain.supporting, chain.contradicting, chain.unknown):
                for item in bucket:
                    value = (item.url or "").strip()
                    if value and value not in references:
                        references.append(value)
                    if len(references) >= 6:
                        break
                if len(references) >= 6:
                    break
            if len(references) >= 6:
                break

        claim_entities: list[str] = []
        for claim in claims:
            for entity in claim.entities:
                value = str(entity).strip()
                if value and value not in claim_entities:
                    claim_entities.append(value)
                if len(claim_entities) >= 20:
                    break
            if len(claim_entities) >= 20:
                break

        item_type = "scam_case" if verdict.label in {"scam", "suspicious"} else "evidence"
        metadata = {
            "source": "verifier",
            "risk_label": verdict.label,
            "score": round(float(verdict.confidence) * 100.0, 2),
            "entities": {"claim_entities": claim_entities},
            "tags": ["verifier", verdict.label, f"evidence:{raw_sources_summary.total_evidence}"],
            "references": references,
            "key_signals_summary": "; ".join(reasons[:3])[:220],
        }
        try:
            result = get_memory_store().add_case(
                text=query,
                metadata=metadata,
                item_type=item_type,
            )
            append_log(
                decision_log,
                stage="memory",
                event="memory_write_success",
                message="Verifier output persisted into memory.",
                source="memory",
                detail={
                    "item_id": result.item.id,
                    "case_id": result.item.case_id,
                    "version": result.item.version,
                    "backend": result.backend,
                    "reason": result.reason,
                },
            )
        except Exception as exc:
            append_log(
                decision_log,
                stage="memory",
                event="memory_write_failed",
                message="Verifier memory write failed, fallback applied.",
                source="memory",
                level="warning",
                detail={"error": f"{exc.__class__.__name__}: {exc}"},
            )
