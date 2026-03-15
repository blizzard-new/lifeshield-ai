from __future__ import annotations

import app.agents.memory_engine.service as memory_service_module
from app.agents.memory_engine.backends import BackendUnavailableError
from app.agents.memory_engine.service import MemoryService, get_memory_service
from app.agents.memory_store import get_memory_store
from app.core.config import get_settings


class _FailBackend:
    def __init__(self, *args, **kwargs) -> None:
        raise BackendUnavailableError("forced failure for fallback test")


def _prepare_env(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("FEATURE_MEMORY", "true")
    monkeypatch.setenv("MEMORY_BACKEND", "chroma")
    monkeypatch.setenv("EMBEDDING_PROVIDER", "sentence_transformers")
    monkeypatch.setenv("EMBEDDING_MODEL", "invalid/model")
    monkeypatch.setenv("MEMORY_STORE_PATH", str(tmp_path / "memory.jsonl"))
    monkeypatch.setenv("CHROMA_PERSIST_DIR", str(tmp_path / "chroma"))
    monkeypatch.setenv("MEMORY_SIM_THRESHOLD", "0.10")
    get_settings.cache_clear()
    get_memory_service.cache_clear()
    get_memory_store.cache_clear()


def test_memory_fallback_to_keyword(monkeypatch, tmp_path) -> None:
    _prepare_env(monkeypatch, tmp_path)

    monkeypatch.setattr(memory_service_module, "ChromaBackend", _FailBackend)
    monkeypatch.setattr(memory_service_module, "TfidfBackend", _FailBackend)

    service = MemoryService()
    service.reset_storage(clear_chroma=True)
    service.add_case(
        text="請先匯款即可保證獲利。",
        metadata={"source": "fallback_test", "domain": "fallback.example", "risk_label": "investment", "score": 90.0},
        item_type="scam_case",
    )
    result = service.search("匯款 保證獲利", k=5)
    assert result.backend == "keyword"
    assert result.memory_hits
    assert result.top_similarity > 0.0

