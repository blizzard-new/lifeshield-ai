from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Protocol

from app.agents.memory_embedder import embed_text as fallback_embed_text


class EmbeddingProvider(Protocol):
    name: str

    def embed_text(self, text: str) -> list[float]:
        ...


@dataclass
class DeterministicEmbeddingProvider:
    name: str = "none"

    def embed_text(self, text: str) -> list[float]:
        return [float(value) for value in fallback_embed_text(text or "")]


class SentenceTransformerEmbeddingProvider:
    name = "sentence_transformers"

    def __init__(self, model_name: str) -> None:
        module = importlib.import_module("sentence_transformers")
        sentence_transformer = getattr(module, "SentenceTransformer", None)
        if sentence_transformer is None:
            raise RuntimeError("sentence_transformers not available")
        self.model = sentence_transformer(model_name)

    def embed_text(self, text: str) -> list[float]:
        vector = self.model.encode([text or ""], normalize_embeddings=True)[0]
        return [float(value) for value in vector]


class OpenAIEmbeddingProvider:
    name = "openai"

    def __init__(self, model_name: str) -> None:
        module = importlib.import_module("openai")
        api_key = (
            __import__("os").environ.get("OPENAI_API_KEY")
            or __import__("os").environ.get("OPENAI_EMBEDDING_API_KEY")
            or ""
        ).strip()
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is empty")
        client_cls = getattr(module, "OpenAI", None)
        if client_cls is None:
            raise RuntimeError("openai.OpenAI is unavailable")
        self.client = client_cls(api_key=api_key)
        self.model_name = model_name

    def embed_text(self, text: str) -> list[float]:
        response = self.client.embeddings.create(model=self.model_name, input=text or "")
        data = getattr(response, "data", None)
        if not data:
            raise RuntimeError("openai embeddings response is empty")
        embedding = getattr(data[0], "embedding", None)
        if not embedding:
            raise RuntimeError("openai embedding vector missing")
        return [float(value) for value in embedding]


def create_embedding_provider(provider: str, model_name: str) -> EmbeddingProvider:
    normalized = (provider or "sentence_transformers").strip().lower()
    if normalized == "openai":
        return OpenAIEmbeddingProvider(model_name=model_name or "text-embedding-3-small")
    if normalized == "sentence_transformers":
        return SentenceTransformerEmbeddingProvider(model_name=model_name or "sentence-transformers/all-MiniLM-L6-v2")
    return DeterministicEmbeddingProvider()

