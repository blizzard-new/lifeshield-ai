from __future__ import annotations

from typing import Any


_LEVEL_TEXT = {
    "low": "低風險",
    "medium": "中度風險",
    "high": "高風險",
}

_TYPE_TEXT = {
    "shopping": "二手交易詐騙",
    "scam": "詐騙",
    "investment": "投資詐騙",
    "job": "求職詐騙",
    "unknown": "可疑內容",
}


def _to_list_text(values: Any) -> str:
    if not isinstance(values, list):
        return ""
    return " ".join(str(item) for item in values if str(item).strip()).lower()


def _signal_hints(result: dict[str, Any]) -> list[str]:
    haystack = " ".join(
        [
            str(result.get("summary", "")).lower(),
            _to_list_text(result.get("reasons")),
            _to_list_text(result.get("suggestions")),
            _to_list_text(result.get("signals")),
        ]
    )

    hints: list[str] = []
    if any(token in haystack for token in ["line", "telegram", "whatsapp", "私訊", "私我", "轉私下", "off-platform"]):
        hints.append("對方正在引導你離開平台")
    if any(token in haystack for token in ["third-party", "第三方", "paypal", "wise", "payment link", "外部付款"]):
        hints.append("並要求使用第三方付款")
    if any(token in haystack for token in ["otp", "cvv", "bank", "card", "個資", "驗證碼", "銀行帳號"]):
        hints.append("並索取銀行或驗證資料")
    if any(token in haystack for token in ["courier", "driver", "物流", "司機取貨"]):
        hints.append("且以司機或物流代取貨降低警覺")
    if any(token in haystack for token in ["form", "forms.gle", "typeform", "填表"]):
        hints.append("並要求你填寫可疑表單")
    if any(token in haystack for token in ["url", "link", "shortener", "bit.ly", "tinyurl", "非官方"]):
        hints.append("連結可能不是官方頁面")

    deduped: list[str] = []
    seen: set[str] = set()
    for hint in hints:
        if hint in seen:
            continue
        seen.add(hint)
        deduped.append(hint)
    return deduped[:2]


def build_assistant_summary(result: dict[str, Any]) -> str:
    level_key = str(result.get("risk_level", "low")).strip().lower()
    risk_level = _LEVEL_TEXT.get(level_key, "中度風險")
    type_key = str(result.get("risk_type", "unknown")).strip().lower()
    risk_type = _TYPE_TEXT.get(type_key, "可疑內容")

    hints = _signal_hints(result)
    if level_key == "high":
        if hints:
            return f"這看起來像{risk_level}的{risk_type}，{''.join(hints)}。"
        return f"這看起來像{risk_level}的{risk_type}，建議先停止互動並進一步查證。"

    if level_key == "medium":
        if hints:
            return f"這個內容有{risk_level}，{''.join(hints)}，建議先不要提供個資或付款。"
        return f"這個內容有{risk_level}，建議先確認來源是否官方再操作。"

    if hints:
        return f"目前判定為{risk_level}，但出現「{hints[0]}」跡象，請持續留意。"
    return f"目前判定為{risk_level}，暫未看到明確詐騙訊號。"
