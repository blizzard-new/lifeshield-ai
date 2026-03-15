from dataclasses import dataclass
import importlib
import math
import re
from functools import lru_cache
from typing import Any

from app.core.config import get_settings


@dataclass
class MemorySearchResult:
    id: str
    similarity: float
    summary: str


def _import_chromadb() -> Any | None:
    try:
        return importlib.import_module("chromadb")
    except Exception:
        return None


def _import_sentence_transformer() -> Any | None:
    try:
        module = importlib.import_module("sentence_transformers")
    except Exception:
        return None
    return getattr(module, "SentenceTransformer", None)


class ChromaMemoryStore:
    def __init__(self) -> None:
        settings = get_settings()
        if not settings.resolved_feature_memory:
            raise RuntimeError("memory feature is disabled")

        chromadb = _import_chromadb()
        if chromadb is None:
            raise RuntimeError("chromadb is not installed")

        self.client = chromadb.PersistentClient(path=settings.resolved_chroma_path)
        self.collection = self.client.get_or_create_collection(
            name=settings.resolved_chroma_collection,
            metadata={"hnsw:space": "cosine"},
        )
        metadata = self.collection.metadata or {}
        self.distance_metric = str(metadata.get("hnsw:space", "cosine")).lower()
        self.model = None

        sentence_transformer_cls = _import_sentence_transformer()
        if sentence_transformer_cls is not None:
            try:
                self.model = sentence_transformer_cls(settings.resolved_embedding_model)
            except Exception:
                self.model = None

    def add_event(self, event_id: str, text: str, metadata: dict[str, Any]) -> None:
        embedding = self._embed_text(text)
        self.collection.add(
            ids=[event_id],
            documents=[text],
            metadatas=[metadata],
            embeddings=[embedding],
        )

    def search_similar(
        self,
        query_text: str,
        top_k: int = 5,
        min_similarity: float = 0.0,
    ) -> list[MemorySearchResult]:
        if self.collection.count() == 0:
            return []

        top_k = max(1, min(top_k, 50))
        embedding = self._embed_text(query_text)
        result = self.collection.query(
            query_embeddings=[embedding],
            n_results=top_k,
            include=["distances", "metadatas"],
        )

        ids: list[str] = result.get("ids", [[]])[0]
        distances: list[float] = result.get("distances", [[]])[0]
        metadatas: list[dict[str, Any]] = result.get("metadatas", [[]])[0]

        output: list[MemorySearchResult] = []
        for idx, event_id in enumerate(ids):
            distance = float(distances[idx]) if idx < len(distances) else 1.0
            similarity = self._distance_to_similarity(distance)
            if similarity < min_similarity:
                continue

            metadata = metadatas[idx] if idx < len(metadatas) and metadatas[idx] else {}
            summary = str(metadata.get("summary", ""))
            output.append(
                MemorySearchResult(
                    id=event_id,
                    similarity=round(similarity, 4),
                    summary=summary,
                )
            )
        return output

    def _distance_to_similarity(self, distance: float) -> float:
        if self.distance_metric == "cosine":
            return max(0.0, min(1.0, 1.0 - distance))
        if self.distance_metric == "l2":
            return max(0.0, min(1.0, 1.0 / (1.0 + distance)))
        if self.distance_metric == "ip":
            return max(0.0, min(1.0, distance))
        return max(0.0, min(1.0, 1.0 / (1.0 + distance)))

    def _embed_text(self, text: str) -> list[float]:
        if self.model is not None:
            vector = self.model.encode([text], normalize_embeddings=True)[0]
            return [float(v) for v in vector]
        return self._placeholder_embedding(text)

    def _placeholder_embedding(self, text: str, dim: int = 128) -> list[float]:
        tokens = re.findall(r"[a-z0-9\u4e00-\u9fff]+", text.lower())
        if not tokens:
            tokens = [text.lower()]

        vector = [0.0 for _ in range(dim)]
        for token in tokens:
            token_bytes = token.encode("utf-8")
            if not token_bytes:
                continue

            index = sum(token_bytes) % dim
            sign = 1.0 if token_bytes[0] % 2 == 0 else -1.0
            weight = 1.0 + (len(token_bytes) / 12.0)
            vector[index] += sign * weight

        norm = math.sqrt(sum(v * v for v in vector))
        if norm == 0:
            return vector
        return [v / norm for v in vector]


@lru_cache
def get_memory_store() -> ChromaMemoryStore | None:
    settings = get_settings()
    if not settings.resolved_feature_memory:
        return None
    try:
        return ChromaMemoryStore()
    except Exception:
        return None
