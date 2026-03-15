from __future__ import annotations

from typing import Any


def _collect_hints(result: dict[str, Any]) -> str:
    fragments: list[str] = []
    for key in ("summary",):
        fragments.append(str(result.get(key, "")))
    for key in ("reasons", "suggestions", "signals"):
        value = result.get(key)
        if isinstance(value, list):
            fragments.extend(str(item) for item in value)
    return " ".join(fragments).lower()


def build_safety_coach_reply(result: dict) -> dict:
    risk_type = str(result.get("risk_type", "unknown")).strip().lower()
    hints = _collect_hints(result)

    safe_reply_examples = [
        "我只會使用平台內建聊天與付款機制，請不要轉到外部通訊軟體。",
        "我不會點擊第三方付款連結，也不會提供銀行帳號、卡號或 OTP。",
        "若需要驗證，請提供官方客服與公告來源，我會自行查證。",
    ]
    next_actions = [
        "暫停交易並保留對話、連結與截圖作為證據。",
        "透過平台官方客服或 165 反詐騙專線確認真偽，再決定是否繼續。",
    ]

    if "form" in hints or "填" in hints:
        safe_reply_examples[2] = "我不會填寫外部表單，請改走平台正式流程。"
    if "driver" in hints or "courier" in hints or "物流" in hints:
        safe_reply_examples[0] = "請使用平台官方物流流程，我不接受私下司機代取貨安排。"
    if risk_type == "investment":
        safe_reply_examples[1] = "我不會依私訊指示匯款投資，請先提供合法執照與官方資訊。"
        next_actions[1] = "先查核公司與牌照資訊，必要時向警方與平台檢舉。"
    elif risk_type == "job":
        safe_reply_examples[1] = "我不會先支付保證金或訓練費，請提供正式聘僱文件。"
        next_actions[0] = "停止提供個資與款項，確認企業真實性後再回覆。"

    return {
        "safe_reply_examples": safe_reply_examples[:3],
        "next_actions": next_actions[:2],
    }
