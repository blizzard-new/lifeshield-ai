from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any


_SEED_CASES_PATH = Path(__file__).resolve().parents[1] / "data" / "seed_cases_marketplace.json"
_TOKEN_RE = re.compile(r"[0-9a-z\u4e00-\u9fff]+", re.IGNORECASE)


def _normalize(text: str) -> str:
    return " ".join((text or "").strip().lower().split())


def _clip(text: str, limit: int = 220) -> str:
    value = _normalize(text)
    if len(value) <= limit:
        return value
    return value[: max(1, limit - 3)] + "..."


@lru_cache(maxsize=1)
def _load_seed_cases() -> list[dict[str, Any]]:
    if not _SEED_CASES_PATH.exists():
        return []
    try:
        payload = json.loads(_SEED_CASES_PATH.read_text(encoding="utf-8-sig"))
    except Exception:
        return []
    if not isinstance(payload, dict):
        return []
    rows = payload.get("cases", [])
    if not isinstance(rows, list):
        return []
    output: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        title = str(row.get("title", "")).strip()
        pattern = str(row.get("pattern", "")).strip()
        snippet = str(row.get("snippet", "")).strip()
        advice = str(row.get("advice", "")).strip()
        if not (title and pattern and snippet and advice):
            continue
        output.append(
            {
                "id": str(row.get("id", "")).strip(),
                "risk_type": str(row.get("risk_type", "shopping")).strip().lower() or "shopping",
                "title": title,
                "pattern": pattern,
                "snippet": snippet,
                "advice": advice,
                "source": "retrieval",
            }
        )
    return output


def _tokenize(text: str) -> set[str]:
    normalized = _normalize(text)
    return {token for token in _TOKEN_RE.findall(normalized) if token}


def _keyword_score(query: str, case: dict[str, Any], requested_risk_type: str | None = None) -> float:
    query_tokens = _tokenize(query)
    if not query_tokens:
        return 0.0
    case_text = " ".join([str(case.get("title", "")), str(case.get("pattern", "")), str(case.get("snippet", ""))])
    case_tokens = _tokenize(case_text)
    if not case_tokens:
        return 0.0
    overlap = query_tokens.intersection(case_tokens)
    score = float(len(overlap)) / float(max(1, len(query_tokens)))
    case_risk = str(case.get("risk_type", "")).lower().strip()
    if requested_risk_type and requested_risk_type == case_risk:
        score += 0.15
    return min(1.0, score)


def _tfidf_scores(query: str, cases: list[dict[str, Any]]) -> list[float] | None:
    docs = [" ".join([str(case.get("title", "")), str(case.get("pattern", "")), str(case.get("snippet", ""))]) for case in cases]
    if not query.strip() or not any(doc.strip() for doc in docs):
        return None
    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.metrics.pairwise import cosine_similarity
    except Exception:
        return None

    try:
        vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), min_df=1, lowercase=True)
        matrix = vectorizer.fit_transform([query, *docs])
        q = matrix[0:1]
        c = matrix[1:]
        rows = cosine_similarity(q, c)[0]
        return [float(value) for value in rows]
    except Exception:
        return None


def _score_seed_cases(query: str, risk_type: str | None = None, limit: int = 3) -> list[dict[str, Any]]:
    cases = _load_seed_cases()
    if not cases:
        return []

    normalized_risk_type = (risk_type or "").strip().lower()
    filtered_cases = list(cases)
    if normalized_risk_type:
        exact = [case for case in cases if str(case.get("risk_type", "")).lower() == normalized_risk_type]
        if exact:
            filtered_cases = [*exact, *[case for case in cases if case not in exact]]

    tfidf_rows = _tfidf_scores(query, filtered_cases)
    scored: list[tuple[float, dict[str, Any]]] = []
    for idx, case in enumerate(filtered_cases):
        keyword = _keyword_score(query, case, requested_risk_type=normalized_risk_type or None)
        tfidf = float(tfidf_rows[idx]) if tfidf_rows and idx < len(tfidf_rows) else 0.0
        score = (0.65 * tfidf) + (0.35 * keyword)
        if tfidf_rows is None:
            score = keyword
        if score <= 0.0 and query.strip():
            continue
        scored.append((score, case))

    if not scored:
        fallback = filtered_cases[:limit]
        return [
            {
                "title": case["title"],
                "pattern": case["pattern"],
                "snippet": _clip(case["snippet"]),
                "advice": case["advice"],
                "source": "retrieval",
            }
            for case in fallback
        ]

    scored.sort(key=lambda item: item[0], reverse=True)
    return [
        {
            "title": case["title"],
            "pattern": case["pattern"],
            "snippet": _clip(case["snippet"]),
            "advice": case["advice"],
            "source": "retrieval",
        }
        for _, case in scored[: max(1, limit)]
    ]


def _memory_similar_cases(query: str, risk_type: str | None = None, limit: int = 3) -> list[dict[str, Any]]:
    if not query.strip():
        return []

    try:
        from app.agents.memory_engine.service import get_memory_service
        from app.core.config import get_settings
    except Exception:
        return []

    try:
        settings = get_settings()
        if not settings.resolved_feature_memory:
            return []
        memory_service = get_memory_service()
        result = memory_service.search(query, k=max(3, limit), filters={"type": ["scam_case", "evidence", "message", "url"]})
    except Exception:
        return []

    out: list[tuple[float, dict[str, Any]]] = []
    for match in result.memory_hits:
        item = match.item
        metadata = item.metadata
        title = str(metadata.risk_label or "").strip() or "Memory case"
        snippet = str(metadata.key_signals_summary or "").strip() or str(item.text or "").strip()
        tags = metadata.tags if isinstance(metadata.tags, list) else []
        pattern = ", ".join(str(tag) for tag in tags[:4] if str(tag).strip()) or "memory_pattern"
        advice = "保留證據並透過平台官方客服或 165 反詐騙管道查證。"
        references = metadata.references if isinstance(metadata.references, list) else []
        if references:
            advice = f"可先查證來源：{str(references[0])[:120]}"

        item_risk = str(metadata.risk_label or "").strip().lower()
        score = float(match.similarity_score or 0.0)
        if risk_type and item_risk == str(risk_type).strip().lower():
            score += 0.1
        out.append(
            (
                score,
                {
                    "title": _clip(title, limit=120),
                    "pattern": _clip(pattern, limit=120),
                    "snippet": _clip(snippet),
                    "advice": _clip(advice, limit=160),
                    "source": "memory",
                },
            )
        )

    out.sort(key=lambda item: item[0], reverse=True)
    return [case for _, case in out[: max(1, limit)]]


def retrieve_similar_cases(text: str, risk_type: str | None = None, top_k: int = 3) -> list[dict]:
    limit = max(1, min(int(top_k or 3), 10))
    query = _normalize(text or "")
    memory_cases = _memory_similar_cases(query, risk_type=risk_type, limit=limit)
    seed_cases = _score_seed_cases(query, risk_type=risk_type, limit=limit)

    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in [*memory_cases, *seed_cases]:
        title = str(row.get("title", "")).strip()
        pattern = str(row.get("pattern", "")).strip()
        snippet = str(row.get("snippet", "")).strip()
        advice = str(row.get("advice", "")).strip()
        if not (title and pattern and snippet and advice):
            continue
        signature = f"{title}|{snippet}"
        if signature in seen:
            continue
        seen.add(signature)
        merged.append(
            {
                "title": title,
                "pattern": pattern,
                "snippet": snippet,
                "advice": advice,
                "source": str(row.get("source", "retrieval")),
            }
        )
        if len(merged) >= limit:
            break
    return merged
