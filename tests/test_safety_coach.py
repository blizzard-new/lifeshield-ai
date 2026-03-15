from __future__ import annotations

from app.core.safety_coach import build_safety_coach_reply


def test_build_safety_coach_reply_default_shape() -> None:
    output = build_safety_coach_reply(
        {
            "risk_level": "high",
            "risk_type": "shopping",
            "reasons": ["要求離開平台聊天", "第三方付款連結"],
        }
    )

    assert isinstance(output.get("safe_reply_examples"), list)
    assert isinstance(output.get("next_actions"), list)
    assert len(output["safe_reply_examples"]) == 3
    assert len(output["next_actions"]) == 2


def test_build_safety_coach_reply_form_hint_override() -> None:
    output = build_safety_coach_reply(
        {
            "risk_level": "medium",
            "risk_type": "shopping",
            "reasons": ["對方要求填寫外部表單驗證"],
        }
    )

    assert any("表單" in item for item in output["safe_reply_examples"])


def test_build_safety_coach_reply_investment_variant() -> None:
    output = build_safety_coach_reply(
        {
            "risk_level": "high",
            "risk_type": "investment",
            "reasons": ["保證獲利投資群"],
        }
    )

    assert any("投資" in item for item in output["safe_reply_examples"])
