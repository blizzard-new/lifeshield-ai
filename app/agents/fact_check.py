from __future__ import annotations

import json
import math
import re
import threading
from hashlib import sha256
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from app.core.config import get_settings
from app.core.redis_cache import get_redis_cache

DATA_PATH = Path(__file__).resolve().parents[2] / "data" / "fact_check" / "cofacts_sample.json"
SUMMARY_MAX_CHARS = 120
DEFAULT_TOP_K = 3
MIN_SHARED_TOKENS = 3

_TRUSTED_EXACT_DOMAINS = {
    "cofacts.tw",
    "www.cofacts.tw",
    "tfc-taiwan.org.tw",
    "www.tfc-taiwan.org.tw",
    "165.npa.gov.tw",
    "www.165.npa.gov.tw",
    "cib.npa.gov.tw",
    "www.cib.npa.gov.tw",
    "cdc.gov.tw",
    "www.cdc.gov.tw",
    "mohw.gov.tw",
    "www.mohw.gov.tw",
    "fda.gov.tw",
    "www.fda.gov.tw",
    "moe.gov.tw",
    "www.moe.gov.tw",
}

_TRUSTED_SUFFIXES = {
    ".gov.tw",
}

_WORD_RE = re.compile(r"[a-z0-9]{2,}")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")

_STOPWORDS = {
    "http",
    "https",
    "www",
    "com",
    "tw",
    "org",
    "wwwcofacts",
}


@dataclass
class _Document:
    title: str
    summary: str
    url: str
    tags: list[str]
    tfidf: dict[str, float]
    norm: float
    token_set: set[str]


@dataclass
class _FactCheckIndex:
    docs: list[_Document]
    idf: dict[str, float]
    size: int


_INDEX_LOCK = threading.Lock()
_INDEX_CACHE: _FactCheckIndex | None = None


def _domain(url: str) -> str:
    netloc = (urlparse(url).netloc or "").strip().lower()
    if netloc.startswith("www."):
        return netloc[4:]
    return netloc


def _is_trusted_source(url: str) -> bool:
    parsed = (urlparse(url).netloc or "").strip().lower()
    if not parsed:
        return False
    if parsed in _TRUSTED_EXACT_DOMAINS:
        return True
    normalized = _domain(url)
    if normalized in _TRUSTED_EXACT_DOMAINS:
        return True
    return any(normalized.endswith(suffix) for suffix in _TRUSTED_SUFFIXES)


def _clip(text: str, max_chars: int = SUMMARY_MAX_CHARS) -> str:
    compact = re.sub(r"\s+", " ", text or "").strip()
    if len(compact) <= max_chars:
        return compact
    if max_chars <= 3:
        return compact[:max_chars]
    return compact[: max_chars - 3] + "..."


def _tokenize(text: str) -> list[str]:
    lowered = (text or "").lower()

    words = [token for token in _WORD_RE.findall(lowered) if token not in _STOPWORDS]

    cjk_chars = _CJK_RE.findall(lowered)
    bigrams: list[str] = []
    if len(cjk_chars) >= 2:
        for i in range(len(cjk_chars) - 1):
            pair = cjk_chars[i] + cjk_chars[i + 1]
            if pair.strip():
                bigrams.append(pair)

    return words + bigrams


def _build_tfidf(tokens_by_doc: list[Counter[str]], idf: dict[str, float]) -> list[tuple[dict[str, float], float]]:
    vectors: list[tuple[dict[str, float], float]] = []
    for counter in tokens_by_doc:
        total = sum(counter.values())
        if total <= 0:
            vectors.append(({}, 0.0))
            continue

        vector: dict[str, float] = {}
        for token, count in counter.items():
            idf_value = idf.get(token)
            if idf_value is None:
                continue
            vector[token] = (count / total) * idf_value

        norm = math.sqrt(sum(value * value for value in vector.values()))
        vectors.append((vector, norm))

    return vectors


def _load_raw_rows() -> list[dict[str, Any]]:
    if not DATA_PATH.exists():
        return []

    try:
        data = json.loads(DATA_PATH.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return []

    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]

    if isinstance(data, dict) and isinstance(data.get("items"), list):
        return [row for row in data["items"] if isinstance(row, dict)]

    return []


def _build_index() -> _FactCheckIndex:
    rows = _load_raw_rows()
    if not rows:
        return _FactCheckIndex(docs=[], idf={}, size=0)

    normalized_rows: list[dict[str, Any]] = []
    counters: list[Counter[str]] = []
    document_frequency: Counter[str] = Counter()

    for row in rows:
        title = str(row.get("title") or "").strip()
        summary = str(row.get("summary") or "").strip()
        url = str(row.get("url") or "").strip()
        tags_raw = row.get("tags", [])

        if not title or not summary or not url or not _is_trusted_source(url):
            continue

        tags: list[str] = []
        if isinstance(tags_raw, list):
            for tag in tags_raw:
                value = str(tag or "").strip()
                if value:
                    tags.append(value)

        full_text = "\n".join([title, summary, " ".join(tags)])
        tokens = _tokenize(full_text)
        if not tokens:
            continue

        counter = Counter(tokens)
        normalized_rows.append(
            {
                "title": title,
                "summary": summary,
                "url": url,
                "tags": tags,
            }
        )
        counters.append(counter)

        for token in counter.keys():
            document_frequency[token] += 1

    size = len(normalized_rows)
    if size == 0:
        return _FactCheckIndex(docs=[], idf={}, size=0)

    idf: dict[str, float] = {}
    for token, df in document_frequency.items():
        idf[token] = math.log((1.0 + size) / (1.0 + df)) + 1.0

    vectors = _build_tfidf(counters, idf)

    docs: list[_Document] = []
    for row, (vector, norm), counter in zip(normalized_rows, vectors, counters):
        docs.append(
            _Document(
                title=row["title"],
                summary=row["summary"],
                url=row["url"],
                tags=row["tags"],
                tfidf=vector,
                norm=norm,
                token_set=set(counter.keys()),
            )
        )

    return _FactCheckIndex(docs=docs, idf=idf, size=size)


def _get_index() -> _FactCheckIndex:
    global _INDEX_CACHE
    if _INDEX_CACHE is not None:
        return _INDEX_CACHE

    with _INDEX_LOCK:
        if _INDEX_CACHE is None:
            _INDEX_CACHE = _build_index()
    return _INDEX_CACHE


def _query_vector(tokens: list[str], idf: dict[str, float]) -> tuple[dict[str, float], float, set[str]]:
    filtered = [token for token in tokens if token in idf]
    if not filtered:
        return {}, 0.0, set()

    counter = Counter(filtered)
    total = sum(counter.values())
    if total <= 0:
        return {}, 0.0, set()

    vector: dict[str, float] = {}
    for token, count in counter.items():
        vector[token] = (count / total) * idf[token]

    norm = math.sqrt(sum(value * value for value in vector.values()))
    return vector, norm, set(counter.keys())


def _rank(index: _FactCheckIndex, query: str, top_k: int) -> list[dict[str, Any]]:
    query_tokens = _tokenize(query)
    vector, norm, token_set = _query_vector(query_tokens, index.idf)
    if norm <= 0.0:
        return []

    ranked: list[dict[str, Any]] = []
    for doc in index.docs:
        if doc.norm <= 0.0:
            continue

        dot = 0.0
        for token, value in vector.items():
            dot += value * doc.tfidf.get(token, 0.0)

        score = dot / (norm * doc.norm) if dot > 0.0 else 0.0
        if score <= 0.0:
            continue

        shared = len(token_set.intersection(doc.token_set))
        ranked.append(
            {
                "score": score,
                "shared_tokens": shared,
                "title": doc.title,
                "summary": doc.summary,
                "url": doc.url,
                "tags": doc.tags,
            }
        )

    ranked.sort(key=lambda item: (item["score"], item["shared_tokens"]), reverse=True)
    return ranked[: max(1, top_k)]


def _threshold() -> float:
    settings = get_settings()
    return settings.resolved_fact_check_threshold


def fact_check(text: str, top_k: int = DEFAULT_TOP_K) -> dict[str, Any]:
    output: dict[str, Any] = {
        "has_related_claim": False,
        "best_score": 0.0,
        "best_match_title": "",
        "best_match_summary": "",
        "reference_links": [],
        "evidence_text": "",
    }

    query = (text or "").strip()
    if not query:
        return output

    settings = get_settings()
    cache = get_redis_cache()
    cache_key = sha256(
        f"{query}|{int(top_k)}|{settings.resolved_fact_check_threshold}".encode("utf-8")
    ).hexdigest()
    cached = cache.get_json("fact_check", cache_key)
    if isinstance(cached, dict):
        cached.setdefault("cache_hit", True)
        return cached

    index = _get_index()
    if not index.docs:
        return output

    ranked = _rank(index, query=query, top_k=top_k)
    if not ranked:
        return output

    best = ranked[0]
    best_score = float(best["score"])
    output["best_score"] = round(best_score, 4)

    threshold = _threshold()
    if best_score < threshold or int(best["shared_tokens"]) < MIN_SHARED_TOKENS:
        return output

    reference_links: list[str] = []
    for row in ranked:
        link = str(row.get("url") or "").strip()
        if not link or link in reference_links or not _is_trusted_source(link):
            continue
        reference_links.append(link)
        if len(reference_links) >= 2:
            break

    output["has_related_claim"] = True
    output["best_match_title"] = str(best["title"])
    output["best_match_summary"] = _clip(str(best["summary"]), max_chars=SUMMARY_MAX_CHARS)
    output["reference_links"] = reference_links

    source_hint = f" Source: {reference_links[0]}" if reference_links else ""
    output["evidence_text"] = (
        f"Fact-check: matched '{best['title']}' (score={best_score:.2f}).{source_hint}"
    ).strip()
    cache.set_json("fact_check", cache_key, output, ttl_sec=settings.resolved_fact_check_cache_ttl_sec)
    return output
