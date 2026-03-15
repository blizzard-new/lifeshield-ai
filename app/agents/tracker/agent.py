"""TrackerAgent – entity enrichment & evidence bundle builder.

Decision log steps:
  1. NER
  2. Wikipedia lookup
  3. Wikidata lookup
  4. Web search
  5. Company registry (TW)
  6. Credibility scoring + overall score
"""
from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any

from app.agents.tracker.company_registry_tw import lookup_company
from app.agents.tracker.credibility import score_source
from app.agents.tracker.ner import extract_entities
from app.agents.tracker.schemas import (
    CompanyRecord,
    Entity,
    SourceEvidence,
    TrackerOutput,
)
from app.agents.tracker.web_search import search as web_search
from app.agents.tracker.wikipedia_client import search_and_summarize
from app.agents.tracker.wikidata_client import search_entity
from app.core.config import get_settings


def _ts() -> str:
    return datetime.now(timezone.utc).isoformat()


def _log_step(log: list[dict[str, Any]], step: int, name: str, detail: dict[str, Any]) -> None:
    log.append({"step": step, "name": name, "timestamp": _ts(), **detail})


class TrackerAgent:
    """Run entity tracking & evidence gathering for a given text."""

    def run(self, text: str, locale: str = "zh-TW") -> TrackerOutput:
        settings = get_settings()
        lang = "zh" if locale.startswith("zh") else "en"
        k = settings.resolved_tracker_web_results

        decision_log: list[dict[str, Any]] = []
        entities:        list[Entity]       = []
        wiki_matches:    list[dict[str, Any]] = []
        wikidata_matches: list[dict[str, Any]] = []
        web_results:     list[SourceEvidence] = []
        company_records: list[CompanyRecord]  = []
        reasons:         list[str]            = []

        # ── Step 1: NER ───────────────────────────────────────────────────────
        t0 = time.perf_counter()
        try:
            entities = extract_entities(text)
        except Exception as exc:
            entities = []
            _log_step(decision_log, 1, "NER", {
                "status": "error", "error": str(exc), "entities": [],
            })
        else:
            _log_step(decision_log, 1, "NER", {
                "status": "ok",
                "entity_count": len(entities),
                "entities": [{"type": e.type, "text": e.text} for e in entities],
                "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
            })

        # Deduplicate query candidates: ORGs + COMPANYs + PERSONs
        query_entities = [
            e for e in entities
            if e.type in {"ORG", "COMPANY", "PERSON"} and len(e.text) >= 2
        ][:5]  # cap to avoid too many external calls

        # ── Step 2: Wikipedia ─────────────────────────────────────────────────
        t0 = time.perf_counter()
        wiki_hits: list[str] = []
        for ent in query_entities:
            result = search_and_summarize(ent.text, lang=lang)
            if result.get("found"):
                result["query"] = ent.text
                wiki_matches.append(result)
                wiki_hits.append(ent.text)
        _log_step(decision_log, 2, "Wikipedia", {
            "status":    "ok",
            "queries":   [e.text for e in query_entities],
            "hits":      wiki_hits,
            "hit_count": len(wiki_hits),
            "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
        })

        # ── Step 3: Wikidata ──────────────────────────────────────────────────
        t0 = time.perf_counter()
        wd_hits: list[str] = []
        for ent in query_entities:
            result = search_entity(ent.text, lang=lang)
            if result.get("found"):
                result["query"] = ent.text
                wikidata_matches.append(result)
                wd_hits.append(ent.text)
        _log_step(decision_log, 3, "Wikidata", {
            "status":    "ok",
            "queries":   [e.text for e in query_entities],
            "hits":      wd_hits,
            "hit_count": len(wd_hits),
            "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
        })

        # ── Step 4: Web search ────────────────────────────────────────────────
        t0 = time.perf_counter()
        search_queries: list[str] = []
        raw_web: list[dict[str, Any]] = []

        # Build queries from high-confidence entities
        for ent in query_entities[:3]:
            q = f"{ent.text} 詐騙 OR scam" if lang == "zh" else f"{ent.text} scam fraud"
            search_queries.append(q)
            results = web_search(q, k=k)
            raw_web.extend(results)

        # Fallback: search the raw text snippet if no entities found
        if not search_queries:
            snippet = text[:120].strip()
            q = f"{snippet} 詐騙" if lang == "zh" else f"{snippet} scam"
            search_queries.append(q)
            raw_web = web_search(q, k=k)

        _log_step(decision_log, 4, "WebSearch", {
            "status":       "ok",
            "queries":      search_queries,
            "result_count": len(raw_web),
            "duration_ms":  round((time.perf_counter() - t0) * 1000, 1),
        })

        # ── Step 5: Company registry ──────────────────────────────────────────
        t0 = time.perf_counter()
        company_queries: list[str] = []
        for ent in entities:
            if ent.type in {"ORG", "COMPANY"}:
                records = lookup_company(ent.text)
                company_records.extend(records)
                company_queries.append(ent.text)
        # dedup by name
        seen_names: set[str] = set()
        unique_companies: list[CompanyRecord] = []
        for cr in company_records:
            if cr.name not in seen_names:
                seen_names.add(cr.name)
                unique_companies.append(cr)
        company_records = unique_companies
        _log_step(decision_log, 5, "CompanyRegistry", {
            "status":       "ok",
            "queries":      company_queries,
            "record_count": len(company_records),
            "records":      [{"name": r.name, "status": r.status} for r in company_records],
            "duration_ms":  round((time.perf_counter() - t0) * 1000, 1),
        })

        # ── Step 6: Credibility scoring ───────────────────────────────────────
        t0 = time.perf_counter()
        signals = {
            "wiki_hit":     int(bool(wiki_matches)),
            "wikidata_hit": int(bool(wikidata_matches)),
        }
        scored_web: list[SourceEvidence] = []
        for item in raw_web:
            url     = str(item.get("url", ""))
            domain  = str(item.get("domain", ""))
            snippet = str(item.get("snippet", ""))
            title   = str(item.get("title", ""))
            cscore, creasons = score_source(domain, url, snippet, signals)
            scored_web.append(SourceEvidence(
                url=url, title=title, snippet=snippet, domain=domain,
                credibility_score=cscore,
                credibility_reasons=creasons,
            ))

        # sort by credibility desc
        scored_web.sort(key=lambda x: x.credibility_score, reverse=True)
        web_results = scored_web

        # overall score: weighted average of top web credibility + wiki/wikidata bonus
        cred_scores = [w.credibility_score for w in scored_web[:5]]
        base_score  = sum(cred_scores) / len(cred_scores) if cred_scores else 50.0
        wiki_bonus  = 5.0 * min(len(wiki_matches), 3)
        wd_bonus    = 5.0 * min(len(wikidata_matches), 3)
        company_bonus = 5.0 if company_records else 0.0
        overall_score = min(100.0, base_score + wiki_bonus + wd_bonus + company_bonus)

        # Build reasons
        if wiki_matches:
            reasons.append(f"Wikipedia 命中 {len(wiki_matches)} 個實體")
        if wikidata_matches:
            reasons.append(f"Wikidata 命中 {len(wikidata_matches)} 個實體")
        if company_records:
            reasons.append(f"工商登記查詢命中 {len(company_records)} 筆記錄")
        if scored_web:
            top = scored_web[0]
            reasons.append(f"最高可信度來源：{top.domain}（{top.credibility_score:.0f}/100）")

        _log_step(decision_log, 6, "CredibilityScoring", {
            "status":          "ok",
            "source_count":    len(scored_web),
            "overall_score":   round(overall_score, 1),
            "wiki_bonus":      wiki_bonus,
            "wikidata_bonus":  wd_bonus,
            "company_bonus":   company_bonus,
            "reasons":         reasons,
            "duration_ms":     round((time.perf_counter() - t0) * 1000, 1),
        })

        return TrackerOutput(
            entities=entities,
            wiki_matches=wiki_matches,
            wikidata_matches=wikidata_matches,
            web_results=web_results,
            company_records=company_records,
            overall_score=round(overall_score, 1),
            reasons=reasons,
            decision_log=decision_log,
        )
