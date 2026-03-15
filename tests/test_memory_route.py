from __future__ import annotations

from app.agents.memory_engine.service import get_memory_service
from app.agents.memory_store import get_memory_store
from app.api.routes.memory import (
    MemoryAddRequest,
    MemorySearchRequest,
    add_memory,
    search_memory,
    search_memory_post,
)
from app.core.config import get_settings


def _prepare_env(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("FEATURE_MEMORY", "true")
    monkeypatch.setenv("MEMORY_BACKEND", "keyword")
    monkeypatch.setenv("EMBEDDING_PROVIDER", "none")
    monkeypatch.setenv("MEMORY_STORE_PATH", str(tmp_path / "memory.jsonl"))
    monkeypatch.setenv("CHROMA_PERSIST_DIR", str(tmp_path / "chroma"))
    monkeypatch.setenv("MEMORY_SIM_THRESHOLD", "0.10")
    get_settings.cache_clear()
    get_memory_service.cache_clear()
    get_memory_store.cache_clear()


def test_memory_add_and_search_routes(monkeypatch, tmp_path) -> None:
    _prepare_env(monkeypatch, tmp_path)
    store = get_memory_store()
    store.clear(clear_chroma=True)

    add_result = add_memory(
        MemoryAddRequest(
            text="官方客服不會要求提供 OTP，要求提供多為詐騙。",
            type="evidence",
            metadata={
                "source": "route_test",
                "domain": "anti-fraud.example",
                "risk_label": "phishing",
                "score": 85.0,
            },
        )
    )
    assert add_result.item.id

    post_result = search_memory_post(
        MemorySearchRequest(
            text="提供 OTP 是詐騙嗎",
            filters={"domain": "anti-fraud.example"},
            k=5,
        )
    )
    assert post_result.memory_hits

    get_result = search_memory(q="提供 OTP 是詐騙嗎")
    assert len(get_result) >= 1

