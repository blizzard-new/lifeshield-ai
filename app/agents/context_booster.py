from __future__ import annotations

# 高風險情境關鍵字清單（繁中詐騙場景）
SCAM_CONTEXT_KEYWORDS: list[str] = [
    # 金流操作
    "匯款", "轉帳", "入金", "出金", "收款帳戶", "轉帳帳號",
    # 投資話術
    "保證獲利", "帶你賺", "穩賺", "穩定獲利", "保證本金",
    "零風險", "絕對獲利", "代操", "老師帶單",
    # 客服詐騙
    "客服退款", "退款", "取消分期", "客服電話",
    # 身份驗證詐騙
    "OTP", "otp", "驗證碼", "簡訊驗證",
    # 帳戶凍結話術
    "凍結帳戶", "帳戶凍結", "解凍", "帳戶異常",
    # 社群誘導
    "加LINE", "加 LINE", "私訊", "群組", "老師",
    # 金流平台
    "金流", "虛擬貨幣", "USDT", "usdt",
]


def detect_context_keywords(text: str) -> dict[str, object]:
    """
    檢測文字中的詐騙情境關鍵字。

    Returns:
        {
            "hit": bool,
            "hits": list[str],   # 命中的關鍵字
            "count": int,
        }
    """
    lowered = (text or "").lower()
    hits = [kw for kw in SCAM_CONTEXT_KEYWORDS if kw.lower() in lowered]
    # 去重（保留順序）
    seen: set[str] = set()
    unique_hits: list[str] = []
    for kw in hits:
        if kw not in seen:
            seen.add(kw)
            unique_hits.append(kw)
    return {
        "hit": len(unique_hits) > 0,
        "hits": unique_hits,
        "count": len(unique_hits),
    }
