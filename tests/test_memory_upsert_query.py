from __future__ import annotations

from app.agents.memory_engine.service import get_memory_service
from app.agents.memory_store import get_memory_store
from app.core.config import get_settings


def _prepare_env(monkeypatch, tmp_path, *, backend: str = "keyword") -> None:
    monkeypatch.setenv("FEATURE_MEMORY", "true")
    monkeypatch.setenv("MEMORY_BACKEND", backend)
    monkeypatch.setenv("EMBEDDING_PROVIDER", "none")
    monkeypatch.setenv("MEMORY_STORE_PATH", str(tmp_path / "memory.jsonl"))
    monkeypatch.setenv("CHROMA_PERSIST_DIR", str(tmp_path / "chroma"))
    monkeypatch.setenv("MEMORY_SIM_THRESHOLD", "0.30")
    monkeypatch.setenv("MEMORY_TOP_K", "5")
    get_settings.cache_clear()
    get_memory_service.cache_clear()
    get_memory_store.cache_clear()


def test_memory_upsert_and_query(monkeypatch, tmp_path) -> None:
    _prepare_env(monkeypatch, tmp_path, backend="keyword")
    store = get_memory_store()
    store.clear(clear_chroma=True)

    first = store.add_case(
        text="老師帶單保證獲利，請先匯款到指定帳戶。",
        metadata={
            "source": "unit_test",
            "domain": "vip-investment.example",
            "risk_label": "investment",
            "score": 92.0,
            "tags": ["investment", "transfer"],
        },
        item_type="scam_case",
    )
    assert first.created is True
    assert first.item.version == 1

    second = store.add_case(
        text="帳號異常請點連結登入並提供 OTP。",
        metadata={
            "source": "unit_test",
            "domain": "secure-login.example",
            "risk_label": "phishing",
            "score": 88.0,
            "tags": ["otp", "link"],
        },
        item_type="scam_case",
    )
    assert second.created is True

    result = store.search("保證獲利 匯款", k=5)
    assert result.memory_hits
    assert result.top_similarity > 0.0
    assert result.backend in {"keyword", "tfidf", "chroma"}
    assert "Top memory matches:" in result.summary

