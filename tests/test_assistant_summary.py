from __future__ import annotations

from app.core.assistant_summary import build_assistant_summary


def test_build_assistant_summary_high_shopping_with_platform_and_payment_hints() -> None:
    summary = build_assistant_summary(
        {
            "risk_level": "high",
            "risk_type": "shopping",
            "reasons": ["對方要求加 LINE 私下聊", "使用第三方付款連結"],
            "signals": [{"label": "Keyword match", "evidence": "line + payment link"}],
        }
    )

    assert "高風險" in summary
    assert "二手交易詐騙" in summary
    assert "離開平台" in summary or "第三方付款" in summary


def test_build_assistant_summary_medium_url_case() -> None:
    summary = build_assistant_summary(
        {
            "risk_level": "medium",
            "risk_type": "unknown",
            "reasons": ["短網址導向不明頁面"],
            "signals": [{"label": "URL risk", "evidence": "bit.ly/abc"}],
        }
    )

    assert "中度風險" in summary
    assert "建議" in summary


def test_build_assistant_summary_low_default() -> None:
    summary = build_assistant_summary({"risk_level": "low", "risk_type": "unknown"})

    assert "低風險" in summary
