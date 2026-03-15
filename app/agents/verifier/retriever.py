from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from app.agents.fact_check import fact_check
from app.agents.verifier.cofacts_client import CofactsClient
from app.agents.verifier.decision_log import append_log, now_iso
from app.agents.verifier.npa165_client import NPA165Client
from app.agents.verifier.schemas import DecisionLogEntry, EvidenceItem

_LOCAL_FACT_PATH = Path(__file__).resolve().parents[3] / "data" / "fact_check" / "cofacts_sample.json"
_WORD_RE = re.compile(r"[a-z0-9]{2,}", re.IGNORECASE)
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _clip(text: str, limit: int = 260) -> str:
    compact = re.sub(r"\s+", " ", text or "").strip()
    if len(compact) <= limit:
        return compact
    return compact[: max(1, limit - 3)] + "..."


def _tokenize(text: str) -> set[str]:
    lowered = (text or "").lower()
    words = set(_WORD_RE.findall(lowered))
    chars = _CJK_RE.findall(lowered)
    bigrams = {chars[idx] + chars[idx + 1] for idx in range(len(chars) - 1)}
    return words.union(bigrams)


def _similarity(query: str, text: str) -> float:
    a = _tokenize(query)
    b = _tokenize(text)
    if not a or not b:
        return 0.0
    score = len(a.intersection(b)) / max(1, len(a))
    return max(0.0, min(1.0, round(score, 4)))


class VerifierRetriever:
    def __init__(
        self,
        cofacts_client: CofactsClient | None = None,
        npa165_client: NPA165Client | None = None,
        local_fact_path: Path = _LOCAL_FACT_PATH,
    ) -> None:
        self.cofacts = cofacts_client or CofactsClient()
        self.npa165 = npa165_client or NPA165Client()
        self.local_fact_path = local_fact_path
        self._local_rows = self._load_local_rows()

    def retrieve_for_claim(
        self,
        claim_text: str,
        k: int = 6,
        decision_log: list[DecisionLogEntry] | None = None,
    ) -> list[EvidenceItem]:
        query = re.sub(r"\s+", " ", claim_text or "").strip()
        top_k = max(1, min(int(k), 20))
        if not query:
            append_log(
                decision_log,
                stage="retriever",
                event="retrieve_skipped_empty_claim",
                message="Skip retrieval because claim text is empty.",
                source="retriever",
                level="warning",
            )
            return []

        all_items: list[EvidenceItem] = []
        source_hits: dict[str, int] = {}
        source_handlers = (
            ("cofacts", self._search_cofacts),
            ("npa165", self._search_npa165),
            ("local_rag", self._search_local_rag),
        )

        for source_name, handler in source_handlers:
            try:
                items = handler(query=query, k=top_k, decision_log=decision_log)
            except Exception as exc:
                append_log(
                    decision_log,
                    stage="retriever",
                    event="retrieve_source_error",
                    message="Retriever source failed and was isolated.",
                    source=source_name,
                    level="error",
                    detail={"error": f"{exc.__class__.__name__}: {exc}"},
                )
                items = []

            source_hits[source_name] = len(items)
            all_items.extend(items)
            append_log(
                decision_log,
                stage="retriever",
                event="retrieve_source_result",
                message="Retriever source completed.",
                source=source_name,
                detail={"hit_count": len(items), "claim_preview": _clip(query, 120)},
            )

        deduped = self._dedupe(all_items)
        deduped.sort(
            key=lambda item: (item.relevance_score * item.credibility_score, item.relevance_score),
            reverse=True,
        )
        top_items = deduped[:top_k]
        append_log(
            decision_log,
            stage="retriever",
            event="retrieve_complete",
            message="All retrieval sources completed.",
            source="retriever",
            detail={
                "claim_preview": _clip(query, 120),
                "source_hits": source_hits,
                "final_hit_count": len(top_items),
            },
        )
        return top_items

    def _search_cofacts(
        self,
        query: str,
        k: int,
        decision_log: list[DecisionLogEntry] | None,
    ) -> list[EvidenceItem]:
        return self.cofacts.search(query=query, k=k, decision_log=decision_log)

    def _search_npa165(
        self,
        query: str,
        k: int,
        decision_log: list[DecisionLogEntry] | None,
    ) -> list[EvidenceItem]:
        rows = self.npa165.fetch_latest_dataset(force_refresh=False, decision_log=decision_log)
        if not rows:
            append_log(
                decision_log,
                stage="retriever",
                event="npa165_dataset_unavailable",
                message="NPA165 dataset unavailable; skip source.",
                source="npa165",
                level="warning",
            )
            return []
        return self.npa165.search(query, k=k, decision_log=decision_log)

    def _search_local_rag(
        self,
        query: str,
        k: int,
        decision_log: list[DecisionLogEntry] | None,
    ) -> list[EvidenceItem]:
        output: list[EvidenceItem] = []

        try:
            fc = fact_check(query, top_k=max(1, min(k, 5)))
        except Exception as exc:
            append_log(
                decision_log,
                stage="local_rag",
                event="fact_check_error",
                message="Local fact_check index failed; continue with fallback rows.",
                source="local_rag",
                level="warning",
                detail={"error": f"{exc.__class__.__name__}: {exc}"},
            )
            fc = {}

        if isinstance(fc, dict) and bool(fc.get("has_related_claim", False)):
            title = str(fc.get("best_match_title", "")).strip()
            summary = str(fc.get("best_match_summary", "")).strip()
            links = fc.get("reference_links", [])
            link = str(links[0]).strip() if isinstance(links, list) and links else ""
            score = float(fc.get("best_score", 0.0) or 0.0)
            output.append(
                EvidenceItem(
                    source="local_rag_fact_check",
                    url=link,
                    title=title or "Local fact-check match",
                    excerpt=_clip(summary or title),
                    relevance_score=max(0.0, min(1.0, score)),
                    credibility_score=0.70,
                    credibility_reasons=["local_fact_check_index"],
                    retrieved_at=now_iso(),
                )
            )

        scored: list[tuple[float, dict[str, Any]]] = []
        for row in self._local_rows:
            title = str(row.get("title", "")).strip()
            summary = str(row.get("summary", "")).strip()
            merged = " ".join([title, summary]).strip()
            if not merged:
                continue
            score = _similarity(query, merged)
            if score <= 0:
                continue
            scored.append((score, row))

        scored.sort(key=lambda item: item[0], reverse=True)
        for score, row in scored[: max(1, min(k, 5))]:
            output.append(
                EvidenceItem(
                    source="local_rag_keyword",
                    url=str(row.get("url", "")).strip(),
                    title=str(row.get("title", "")).strip() or None,
                    excerpt=_clip(str(row.get("summary", "")).strip() or str(row.get("title", "")).strip()),
                    relevance_score=round(float(score), 4),
                    credibility_score=0.65,
                    credibility_reasons=["local_keyword_similarity"],
                    retrieved_at=now_iso(),
                )
            )

        append_log(
            decision_log,
            stage="local_rag",
            event="local_rag_complete",
            message="Local RAG retrieval completed.",
            source="local_rag",
            detail={"hit_count": len(output)},
        )
        return output

    def _load_local_rows(self) -> list[dict[str, Any]]:
        if not self.local_fact_path.exists():
            return []
        try:
            payload = json.loads(self.local_fact_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return []
        if isinstance(payload, list):
            return [row for row in payload if isinstance(row, dict)]
        if isinstance(payload, dict) and isinstance(payload.get("items"), list):
            return [row for row in payload["items"] if isinstance(row, dict)]
        return []

    def _dedupe(self, items: list[EvidenceItem]) -> list[EvidenceItem]:
        output: list[EvidenceItem] = []
        seen: set[tuple[str, str, str]] = set()
        for item in items:
            key = (
                (item.source or "").strip().lower(),
                (item.url or "").strip().lower(),
                _clip(item.excerpt or "", 120).lower(),
            )
            if key in seen:
                continue
            seen.add(key)
            output.append(item)
        return output
