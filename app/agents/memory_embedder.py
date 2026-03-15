from __future__ import annotations

import hashlib
import math
import threading
import unicodedata
from collections import Counter
from functools import lru_cache
from typing import Any

try:
    import numpy as np
except Exception:
    np = None

try:
    from sklearn.feature_extraction.text import TfidfVectorizer
except Exception:
    TfidfVectorizer = None

_FALLBACK_DIM = 256
_MAX_INDEX_CACHE = 2
_INDEX_CACHE_LOCK = threading.Lock()
_INDEX_CACHE: dict[str, dict[str, Any]] = {}
_INDEX_CACHE_ORDER: list[str] = []


def _normalize(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text or "")
    normalized = " ".join(normalized.lower().split())
    return normalized.strip()


@lru_cache(maxsize=4096)
def _char_ngrams(text: str, min_n: int = 3, max_n: int = 5) -> tuple[str, ...]:
    content = _normalize(text)
    if not content:
        return tuple()

    padded = f" {content} "
    output: list[str] = []
    length = len(padded)
    for n in range(min_n, max_n + 1):
        if length < n:
            continue
        for idx in range(length - n + 1):
            output.append(padded[idx : idx + n])
    return tuple(output)


def _stable_index(token: str, dim: int) -> tuple[int, float]:
    digest = hashlib.sha1(token.encode("utf-8")).digest()
    index = int.from_bytes(digest[:4], byteorder="little", signed=False) % dim
    sign = 1.0 if digest[4] % 2 == 0 else -1.0
    return index, sign


@lru_cache(maxsize=4096)
def _fallback_dense_embedding(text: str, dim: int = _FALLBACK_DIM) -> tuple[float, ...]:
    grams = _char_ngrams(text)
    if not grams:
        return tuple(0.0 for _ in range(dim))

    vector = [0.0 for _ in range(dim)]
    for gram in grams:
        index, sign = _stable_index(gram, dim)
        vector[index] += sign

    norm = math.sqrt(sum(value * value for value in vector))
    if norm <= 0.0:
        return tuple(vector)
    return tuple(value / norm for value in vector)


def embed_text(text: str) -> list[float]:
    """Return a lightweight deterministic embedding for a single text."""
    return list(_fallback_dense_embedding(_normalize(text)))


def _fallback_sparse_vector(text: str) -> dict[str, float]:
    grams = _char_ngrams(text)
    if not grams:
        return {}

    counts = Counter(grams)
    total = float(sum(counts.values()))
    if total <= 0.0:
        return {}

    vector: dict[str, float] = {}
    for token, count in counts.items():
        vector[token] = count / total

    norm = math.sqrt(sum(value * value for value in vector.values()))
    if norm <= 0.0:
        return {}
    for token in list(vector.keys()):
        vector[token] = vector[token] / norm
    return vector


def _fallback_char_vector(text: str) -> dict[str, float]:
    content = _normalize(text)
    if not content:
        return {}

    counts = Counter(ch for ch in content if not ch.isspace())
    total = float(sum(counts.values()))
    if total <= 0.0:
        return {}

    vector: dict[str, float] = {}
    for token, count in counts.items():
        vector[token] = count / total

    norm = math.sqrt(sum(value * value for value in vector.values()))
    if norm <= 0.0:
        return {}
    for token in list(vector.keys()):
        vector[token] = vector[token] / norm
    return vector


def _cosine_sparse(a: dict[str, float], b: dict[str, float]) -> float:
    if not a or not b:
        return 0.0
    if len(a) > len(b):
        a, b = b, a
    dot = 0.0
    for token, value in a.items():
        dot += value * b.get(token, 0.0)
    return max(0.0, min(1.0, dot))


def _build_sklearn_index(texts: list[str], signature: str) -> dict[str, Any]:
    if TfidfVectorizer is None:
        raise RuntimeError("sklearn not available")

    vectorizer = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(3, 5),
        lowercase=True,
        norm="l2",
        min_df=1,
    )
    matrix = vectorizer.fit_transform(texts)
    return {
        "mode": "sklearn",
        "signature": signature,
        "vectorizer": vectorizer,
        "matrix": matrix,
        "size": len(texts),
    }


def _build_fallback_index(texts: list[str], signature: str) -> dict[str, Any]:
    dense_vectors = [embed_text(text) for text in texts]
    sparse_vectors = [_fallback_sparse_vector(text) for text in texts]
    char_vectors = [_fallback_char_vector(text) for text in texts]
    return {
        "mode": "fallback",
        "signature": signature,
        "dense_vectors": dense_vectors,
        "sparse_vectors": sparse_vectors,
        "char_vectors": char_vectors,
        "size": len(texts),
    }


def _cache_put(signature: str, index: dict[str, Any]) -> None:
    with _INDEX_CACHE_LOCK:
        _INDEX_CACHE[signature] = index
        if signature in _INDEX_CACHE_ORDER:
            _INDEX_CACHE_ORDER.remove(signature)
        _INDEX_CACHE_ORDER.append(signature)

        while len(_INDEX_CACHE_ORDER) > _MAX_INDEX_CACHE:
            stale = _INDEX_CACHE_ORDER.pop(0)
            _INDEX_CACHE.pop(stale, None)


def _cache_get(signature: str) -> dict[str, Any] | None:
    with _INDEX_CACHE_LOCK:
        index = _INDEX_CACHE.get(signature)
        if index is None:
            return None
        if signature in _INDEX_CACHE_ORDER:
            _INDEX_CACHE_ORDER.remove(signature)
            _INDEX_CACHE_ORDER.append(signature)
        return index


def build_similarity_index(texts: list[str]) -> dict[str, Any]:
    normalized_texts = [_normalize(text) for text in texts]
    corpus_blob = "\n".join(normalized_texts)
    signature = hashlib.sha256(corpus_blob.encode("utf-8")).hexdigest()

    cached = _cache_get(signature)
    if cached is not None:
        return cached

    if TfidfVectorizer is not None:
        try:
            index = _build_sklearn_index(normalized_texts, signature=signature)
            _cache_put(signature, index)
            return index
        except Exception:
            pass

    index = _build_fallback_index(normalized_texts, signature=signature)
    _cache_put(signature, index)
    return index


def similarity_scores(query_text: str, index: dict[str, Any]) -> list[float]:
    if not index:
        return []

    query = _normalize(query_text)
    mode = str(index.get("mode", "fallback"))

    if mode == "sklearn":
        try:
            vectorizer = index["vectorizer"]
            matrix = index["matrix"]
            query_vec = vectorizer.transform([query])
            scores = (matrix @ query_vec.T).toarray().ravel()
            return [max(0.0, min(1.0, float(score))) for score in scores]
        except Exception:
            mode = "fallback"

    if mode != "fallback":
        return []

    dense_vectors = index.get("dense_vectors", [])
    sparse_vectors = index.get("sparse_vectors", [])
    char_vectors = index.get("char_vectors", [])

    query_dense = embed_text(query)
    query_sparse = _fallback_sparse_vector(query)
    query_char = _fallback_char_vector(query)

    scores: list[float] = []
    max_len = max(len(dense_vectors), len(sparse_vectors), len(char_vectors))
    for idx in range(max_len):
        dense_score = 0.0
        sparse_score = 0.0
        char_score = 0.0
        has_dense = idx < len(dense_vectors)
        has_sparse = idx < len(sparse_vectors)
        has_char = idx < len(char_vectors)

        if has_dense:
            dense_score = cosine_similarity(query_dense, dense_vectors[idx])
        if has_sparse:
            sparse_score = _cosine_sparse(query_sparse, sparse_vectors[idx])
        if has_char:
            char_score = _cosine_sparse(query_char, char_vectors[idx])

        ngram_score = 0.0
        if has_dense and has_sparse:
            ngram_score = (0.7 * dense_score) + (0.3 * sparse_score)
        elif has_dense:
            ngram_score = dense_score
        elif has_sparse:
            ngram_score = sparse_score

        if has_char:
            char_adjusted = min(1.0, char_score * 1.06)
            score = max(ngram_score, char_adjusted)
        else:
            score = ngram_score
        scores.append(max(0.0, min(1.0, score)))

    return scores


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0

    if np is not None:
        va = np.array(a, dtype=float)
        vb = np.array(b, dtype=float)
        denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
        if denom <= 0.0:
            return 0.0
        value = float(np.dot(va, vb) / denom)
        return max(0.0, min(1.0, value))

    dot = 0.0
    na = 0.0
    nb = 0.0
    for av, bv in zip(a, b):
        dot += av * bv
        na += av * av
        nb += bv * bv
    denom = math.sqrt(na) * math.sqrt(nb)
    if denom <= 0.0:
        return 0.0
    value = dot / denom
    return max(0.0, min(1.0, value))
