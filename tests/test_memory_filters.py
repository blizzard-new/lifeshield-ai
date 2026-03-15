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
    monkeypatch.setenv("MEMORY_SIM_THRESHOLD", "0.10")
    get_settings.cache_clear()
    get_memory_service.cache_clear()
    get_memory_store.cache_clear()


def test_memory_filters_domain_user_type(monkeypatch, tmp_path) -> None:
    _prepare_env(monkeypatch, tmp_path)
    store = get_memory_store()
    store.clear(clear_chroma=True)

    store.add_case(
        text="案例 A：投資保證獲利，請先匯款。",
        metadata={
            "source": "test",
            "domain": "a.example",
            "risk_label": "investment",
            "score": 90.0,
            "entities": {"tax_id": ["12345678"]},
            "tags": ["investment"],
        },
        item_type="scam_case",
        user_id="u1",
    )
    store.add_case(
        text="案例 B：帳號異常，請輸入 OTP。",
        metadata={
            "source": "test",
            "domain": "b.example",
            "risk_label": "phishing",
            "score": 88.0,
            "entities": {"tax_id": ["87654321"]},
            "tags": ["otp"],
        },
        item_type="evidence",
        user_id="u2",
    )

    by_domain = store.search("匯款", filters={"domain": "a.example"}, k=5)
    assert by_domain.memory_hits
    assert all(match.item.metadata.domain == "a.example" for match in by_domain.memory_hits)

    by_user_type = store.search("OTP", filters={"user_id": "u2", "type": ["evidence"]}, k=5)
    assert by_user_type.memory_hits
    assert all(match.item.user_id == "u2" for match in by_user_type.memory_hits)
    assert all(match.item.type == "evidence" for match in by_user_type.memory_hits)

