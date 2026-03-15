from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from functools import lru_cache
from typing import Any

from app.core.config import get_settings


def _normalize(text: str) -> str:
    value = unicodedata.normalize("NFKC", text or "").lower()
    value = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value


@lru_cache(maxsize=1)
def load_or_build_vectorizer() -> dict[str, Any]:
    settings = get_settings()
    analyzer = settings.resolved_tfidf_analyzer
    ngram_range = settings.resolved_tfidf_ngram_range
    try:
        from sklearn.feature_extraction.text import TfidfVectorizer

        vectorizer = TfidfVectorizer(
            analyzer=analyzer,
            ngram_range=ngram_range,
            min_df=1,
            lowercase=True,
        )
        return {"enabled": True, "backend": "sklearn", "vectorizer": vectorizer}
    except Exception:
        return {"enabled": True, "backend": "fallback", "vectorizer": None}


def _char_ngrams(text: str, ngram_range: tuple[int, int]) -> Counter[str]:
    low, high = ngram_range
    compact = re.sub(r"\s+", "", text)
    output: Counter[str] = Counter()
    for n in range(low, high + 1):
        if len(compact) < n:
            continue
        for i in range(0, len(compact) - n + 1):
            token = compact[i : i + n]
            output[token] += 1
    return output


def _cosine_counter(a: Counter[str], b: Counter[str]) -> float:
    if not a or not b:
        return 0.0
    common = set(a.keys()) & set(b.keys())
    dot = float(sum(a[k] * b[k] for k in common))
    norm_a = math.sqrt(sum(v * v for v in a.values()))
    norm_b = math.sqrt(sum(v * v for v in b.values()))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def variant_match_score(text: str, corpus: list[str]) -> dict[str, Any]:
    settings = get_settings()
    threshold = settings.resolved_tfidf_threshold
    if not settings.resolved_feature_tfidf_variant:
        return {
            "enabled": False,
            "score": 0.0,
            "threshold": threshold,
            "hit": False,
            "matched_example": "",
        }

    query = _normalize(text)
    clean_corpus = [_normalize(item) for item in corpus if _normalize(item)]
    if not query or not clean_corpus:
        return {
            "enabled": True,
            "score": 0.0,
            "threshold": threshold,
            "hit": False,
            "matched_example": "",
        }

    state = load_or_build_vectorizer()
    backend = state.get("backend")
    best_score = 0.0
    best_text = ""

    if backend == "sklearn":
        try:
            from sklearn.metrics.pairwise import cosine_similarity

            vectorizer = state["vectorizer"]
            docs = [query, *clean_corpus]
            matrix = vectorizer.fit_transform(docs)
            q = matrix[0:1]
            c = matrix[1:]
            scores = cosine_similarity(q, c)[0]
            for idx, score in enumerate(scores):
                value = float(score)
                if value > best_score:
                    best_score = value
                    best_text = clean_corpus[idx]
        except Exception:
            backend = "fallback"

    if backend == "fallback":
        ngram_range = settings.resolved_tfidf_ngram_range
        query_tokens = _char_ngrams(query, ngram_range=ngram_range)
        for item in clean_corpus:
            score = _cosine_counter(query_tokens, _char_ngrams(item, ngram_range=ngram_range))
            if score > best_score:
                best_score = score
                best_text = item

    return {
        "enabled": True,
        "score": round(float(best_score), 4),
        "threshold": threshold,
        "hit": float(best_score) >= threshold,
        "matched_example": best_text[:120],
        "backend": backend,
    }

