from __future__ import annotations

import app.services.similar_case_service as similar_case_module
from app.services.similar_case_service import retrieve_similar_cases


def test_retrieve_similar_cases_returns_expected_shape() -> None:
    rows = retrieve_similar_cases(
        text="買家要我加 LINE 私訊，說平台付款壞掉改用第三方付款連結",
        risk_type="shopping",
        top_k=3,
    )

    assert rows
    assert len(rows) <= 3
    for row in rows:
        assert row.get("title")
        assert row.get("pattern")
        assert row.get("snippet")
        assert row.get("advice")


def test_retrieve_similar_cases_fallback_when_query_empty() -> None:
    rows = retrieve_similar_cases(text="", risk_type="shopping", top_k=2)

    assert len(rows) == 2
    assert all(row.get("title") for row in rows)


def test_retrieve_similar_cases_prefers_memory_when_available(monkeypatch) -> None:
    monkeypatch.setattr(
        similar_case_module,
        "_memory_similar_cases",
        lambda query, risk_type=None, limit=3: [
            {
                "title": "Memory matched case",
                "pattern": "memory_pattern",
                "snippet": "memory snippet",
                "advice": "memory advice",
                "source": "memory",
            }
        ],
    )
    monkeypatch.setattr(
        similar_case_module,
        "_score_seed_cases",
        lambda query, risk_type=None, limit=3: [
            {
                "title": "Seed case",
                "pattern": "seed_pattern",
                "snippet": "seed snippet",
                "advice": "seed advice",
                "source": "retrieval",
            }
        ],
    )

    rows = retrieve_similar_cases(text="query text", risk_type="shopping", top_k=2)

    assert rows[0]["title"] == "Memory matched case"
    assert rows[0]["source"] == "memory"
