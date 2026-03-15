from __future__ import annotations


_KEYWORDS = [
    "匯款",
    "入金",
    "客服退款",
    "OTP",
    "帳戶凍結",
    "保證獲利",
    "投資群",
]


def detect_image_signals(ocr_text: str) -> dict[str, object]:
    text = (ocr_text or "").lower()
    matched: list[str] = []
    seen: set[str] = set()
    for keyword in _KEYWORDS:
        token = keyword.lower()
        if token in text and keyword not in seen:
            seen.add(keyword)
            matched.append(keyword)

    score = 0.0
    if matched:
        score = min(1.0, 0.2 + 0.2 * len(matched))

    return {
        "image_risk_score": round(score, 4),
        "signals": matched,
    }

