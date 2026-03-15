from __future__ import annotations

import json
import math
import re
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from app.agents.memory_engine.embedding_provider import EmbeddingProvider
from app.agents.memory_engine.schemas import MemoryItem

try:
    from sklearn.feature_extraction.text import TfidfVectorizer
except Exception:  # pragma: no cover - optional dependency
    TfidfVectorizer = None


_WORD_RE = re.compile(r"[a-z0-9]{2,}", re.IGNORECASE)
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_PROJECT_ROOT = Path(__file__).resolve().parents[3]


class BackendUnavailableError(RuntimeError):
    pass


def _tokenize(text: str) -> set[str]:
    lowered = (text or "").lower()
    words = set(_WORD_RE.findall(lowered))
    chars = _CJK_RE.findall(lowered)
    bigrams = {chars[idx] + chars[idx + 1] for idx in range(len(chars) - 1)}
    return words.union(bigrams)


def _keyword_overlap(query: str, doc: str) -> float:
    lhs = _tokenize(query)
    rhs = _tokenize(doc)
    if not lhs or not rhs:
        return 0.0
    return max(0.0, min(1.0, len(lhs.intersection(rhs)) / max(1, len(lhs))))


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = 0.0
    aa = 0.0
    bb = 0.0
    for av, bv in zip(a, b):
        dot += av * bv
        aa += av * av
        bb += bv * bv
    denom = math.sqrt(aa) * math.sqrt(bb)
    if denom <= 0:
        return 0.0
    return max(0.0, min(1.0, dot / denom))


class JsonlMemoryRepository:
    def __init__(self, path: str | Path) -> None:
        candidate = Path(path)
        if not candidate.is_absolute():
            candidate = _PROJECT_ROOT / candidate
        self.path = candidate
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.write_text("", encoding="utf-8")

    def load_items(self) -> list[MemoryItem]:
        rows: list[MemoryItem] = []
        try:
            with self.path.open("r", encoding="utf-8") as fh:
                for line in fh:
                    content = line.strip()
                    if not content:
                        continue
                    try:
                        payload = json.loads(content)
                        rows.append(MemoryItem.model_validate(payload))
                    except Exception:
                        legacy = self._legacy_to_item(payload if isinstance(payload, dict) else {})
                        if legacy is not None:
                            rows.append(legacy)
                            continue
                        continue
        except Exception:
            return []
        return rows

    def append_item(self, item: MemoryItem) -> None:
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(item.model_dump(), ensure_ascii=False) + "\n")

    def clear(self) -> None:
        self.path.write_text("", encoding="utf-8")

    def _legacy_to_item(self, row: dict[str, Any]) -> MemoryItem | None:
        record_id = str(row.get("record_id", "")).strip()
        text = str(row.get("text_redacted", "")).strip()
        if not record_id or not text:
            return None
        metadata = row.get("metadata", {}) if isinstance(row.get("metadata"), dict) else {}
        payload = {
            "id": record_id,
            "created_at": str(row.get("created_at", "")),
            "type": str(row.get("type", "scam_case")) or "scam_case",
            "text": text,
            "metadata": {
                "source": str(metadata.get("source", "legacy_memory")),
                "domain": str(metadata.get("domain", "")),
                "risk_label": str(row.get("risk_label", metadata.get("risk_label", "unknown"))),
                "score": float(row.get("confidence", metadata.get("confidence", 0.0) or 0.0)) * 100.0,
                "entities": metadata.get("entities", {}),
                "tags": metadata.get("tags", []),
                "references": metadata.get("references", []),
                "key_signals_summary": str(row.get("key_signals_summary", metadata.get("key_signals_summary", ""))),
            },
            "user_id": metadata.get("user_id"),
            "session_id": metadata.get("session_id"),
            "text_hash": str(row.get("text_hash", "")),
            "case_id": str(row.get("case_id", f"legacy_{record_id[:12]}")),
            "version": int(row.get("version", 1) or 1),
            "expires_at": row.get("expires_at"),
        }
        try:
            return MemoryItem.model_validate(payload)
        except Exception:
            return None


class KeywordBackend:
    name = "keyword"

    def upsert(self, item: MemoryItem) -> None:
        return None

    def search(
        self,
        query_text: str,
        items: list[MemoryItem],
        k: int,
    ) -> list[tuple[str, float, list[str]]]:
        scored: list[tuple[str, float, list[str]]] = []
        for item in items:
            score = _keyword_overlap(query_text, item.text)
            if score <= 0:
                continue
            scored.append((item.id, round(score, 6), ["keyword_overlap"]))
        scored.sort(key=lambda row: row[1], reverse=True)
        return scored[: max(1, min(int(k), 50))]


class TfidfBackend:
    name = "tfidf"

    def __init__(self) -> None:
        if TfidfVectorizer is None:
            raise BackendUnavailableError("sklearn is unavailable")

    def upsert(self, item: MemoryItem) -> None:
        return None

    def search(
        self,
        query_text: str,
        items: list[MemoryItem],
        k: int,
    ) -> list[tuple[str, float, list[str]]]:
        if not items:
            return []
        docs = [item.text for item in items]
        vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), lowercase=True, norm="l2", min_df=1)
        matrix = vectorizer.fit_transform(docs)
        query_vec = vectorizer.transform([query_text or ""])
        values = (matrix @ query_vec.T).toarray().ravel().tolist()
        scored: list[tuple[str, float, list[str]]] = []
        for item, score in zip(items, values):
            value = max(0.0, min(1.0, float(score)))
            if value <= 0:
                continue
            scored.append((item.id, round(value, 6), ["tfidf_char_ngram_similarity"]))
        scored.sort(key=lambda row: row[1], reverse=True)
        return scored[: max(1, min(int(k), 50))]


class ChromaBackend:
    name = "chroma"

    def __init__(
        self,
        *,
        persist_dir: str,
        embedding_provider: EmbeddingProvider,
        collection_cases: str,
        collection_users: str,
        collection_evidence: str,
        metric: str = "cosine",
    ) -> None:
        try:
            import chromadb
        except Exception as exc:  # pragma: no cover - optional dependency
            raise BackendUnavailableError(f"chromadb unavailable: {exc.__class__.__name__}") from exc

        self.embedding_provider = embedding_provider
        self.client = chromadb.PersistentClient(path=str(persist_dir))
        self.metric = metric if metric in {"cosine", "l2", "ip"} else "cosine"
        self.collections = {
            "cases": self.client.get_or_create_collection(
                name=collection_cases,
                metadata={"hnsw:space": self.metric},
            ),
            "users": self.client.get_or_create_collection(
                name=collection_users,
                metadata={"hnsw:space": self.metric},
            ),
            "evidence": self.client.get_or_create_collection(
                name=collection_evidence,
                metadata={"hnsw:space": self.metric},
            ),
        }

    def _collection_key(self, item_type: str) -> str:
        if item_type in {"scam_case"}:
            return "cases"
        if item_type in {"user_event", "message"}:
            return "users"
        return "evidence"

    def _distance_to_similarity(self, value: float) -> float:
        if self.metric == "cosine":
            return max(0.0, min(1.0, 1.0 - float(value)))
        if self.metric == "ip":
            return max(0.0, min(1.0, float(value)))
        return max(0.0, min(1.0, 1.0 / (1.0 + float(value))))

    def upsert(self, item: MemoryItem) -> None:
        collection = self.collections[self._collection_key(item.type)]
        metadata = {
            "type": item.type,
            "user_id": item.user_id or "",
            "session_id": item.session_id or "",
            "domain": item.metadata.domain or "",
            "risk_label": item.metadata.risk_label or "",
            "score": float(item.metadata.score or 0.0),
            "case_id": item.case_id,
            "version": int(item.version),
            "source": item.metadata.source or "",
            "tags": ",".join(item.metadata.tags[:10]),
        }
        embedding = self.embedding_provider.embed_text(item.text)
        collection.upsert(
            ids=[item.id],
            documents=[item.text],
            metadatas=[metadata],
            embeddings=[embedding],
        )

    def search(
        self,
        query_text: str,
        items: list[MemoryItem],
        k: int,
    ) -> list[tuple[str, float, list[str]]]:
        if not items:
            return []
        candidate_ids = {item.id for item in items}
        query_vector = self.embedding_provider.embed_text(query_text)
        output: dict[str, tuple[float, list[str]]] = {}
        n_results = max(10, min(max(1, int(k)) * 5, 100))
        for collection in self.collections.values():
            try:
                result = collection.query(
                    query_embeddings=[query_vector],
                    n_results=n_results,
                    include=["distances", "metadatas", "ids"],
                )
            except Exception as exc:
                raise BackendUnavailableError(f"chroma query failed: {exc.__class__.__name__}") from exc
            ids = result.get("ids", [[]])[0]
            distances = result.get("distances", [[]])[0]
            metadatas = result.get("metadatas", [[]])[0]
            for idx, item_id in enumerate(ids):
                if item_id not in candidate_ids:
                    continue
                similarity = self._distance_to_similarity(float(distances[idx]) if idx < len(distances) else 1.0)
                reasons = ["chroma_vector_search"]
                if idx < len(metadatas) and isinstance(metadatas[idx], dict):
                    domain = str(metadatas[idx].get("domain", "")).strip()
                    if domain and domain in (query_text or ""):
                        reasons.append("domain_mentioned_in_query")
                previous = output.get(item_id)
                if previous is None or similarity > previous[0]:
                    output[item_id] = (round(similarity, 6), reasons)

        ranked = sorted(output.items(), key=lambda row: row[1][0], reverse=True)
        return [(item_id, score_reason[0], score_reason[1]) for item_id, score_reason in ranked[: max(1, int(k))]]


def score_near_duplicate(source: str, target: str) -> float:
    if not source or not target:
        return 0.0
    keyword = _keyword_overlap(source, target)
    compact_source = re.sub(r"\W+", "", source.lower())
    compact_target = re.sub(r"\W+", "", target.lower())
    if compact_source and compact_target:
        shorter = compact_source if len(compact_source) <= len(compact_target) else compact_target
        longer = compact_target if shorter is compact_source else compact_source
        if len(shorter) >= 8 and shorter in longer:
            return max(keyword, 0.95)
    ratio = SequenceMatcher(a=source, b=target).ratio()
    return max(keyword, float(ratio))
