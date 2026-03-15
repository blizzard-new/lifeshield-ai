from __future__ import annotations

from app.agents.memory_engine.service import get_memory_service
from app.agents.memory_store import get_memory_store
from app.core.config import get_settings


def _prepare_env(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("FEATURE_MEMORY", "true")
    monkeypatch.setenv("MEMORY_BACKEND", "keyword")
    monkeypatch.setenv("EMBEDDING_PROVIDER", "none")
    monkeypatch.setenv("MEMORY_STORE_PATH", str(tmp_path / "memory.jsonl"))
    monkeypatch.setenv("CHROMA_PERSIST_DIR", str(tmp_path / "chroma"))
    monkeypatch.setenv("MEMORY_NEAR_DUP_THRESHOLD", "0.50")
    get_settings.cache_clear()
    get_memory_service.cache_clear()
    get_memory_store.cache_clear()


def test_memory_dedup_and_versioning(monkeypatch, tmp_path) -> None:
    _prepare_env(monkeypatch, tmp_path)
    store = get_memory_store()
    store.clear(clear_chroma=True)

    first = store.add_case(
        text="保證獲利 20%，請先匯款。",
        metadata={"source": "test", "domain": "a.example", "risk_label": "investment", "score": 90.0},
        item_type="scam_case",
    )
    assert first.created is True
    assert first.item.version == 1

    second = store.add_case(
        text="保證獲利 20%，請先匯款。",
        metadata={"source": "test", "domain": "a.example", "risk_label": "investment", "score": 90.0},
        item_type="scam_case",
    )
    assert second.created is False
    assert second.reason == "exact_duplicate_skipped"
    assert second.item.id == first.item.id

    third = store.add_case(
        text="保證獲利 20%，請盡快匯款到同一帳戶。",
        metadata={"source": "test", "domain": "a.example", "risk_label": "investment", "score": 92.0},
        item_type="scam_case",
    )
    assert third.created is True
    assert third.item.case_id == first.item.case_id
    assert third.item.version >= 2
