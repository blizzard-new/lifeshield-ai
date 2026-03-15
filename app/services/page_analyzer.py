from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse


_MAX_TEXT_LEN = 6000

_PLATFORM_HINTS: dict[str, list[str]] = {
    "threads": ["threads.net", "threads", "#threads"],
    "facebook": ["facebook.com", "fb.com", "facebook", "fb"],
    "instagram": ["instagram.com", "instagr.am", "instagram", "ig"],
    "marketplace": ["marketplace", "二手", "拍賣", "賣家", "買家"],
    "ecommerce": ["shop", "store", "購物", "下單", "結帳", "cart", "checkout"],
}

_PAGE_SIGNAL_RULES: list[tuple[str, str, str]] = [
    ("off-platform transaction hints", "pattern", r"(加line|加賴|私訊|私聊|轉私下|line\s?id|telegram|whatsapp)"),
    ("payment-link hints", "url", r"(付款連結|payment\s?link|pay\.|reurl\.cc|bit\.ly|tinyurl|短網址)"),
    ("suspicious shipping / courier wording", "pattern", r"(超商代碼|物流單號|宅配|貨到付款|運費補差)"),
    ("fake escrow wording", "pattern", r"(第三方擔保|平台擔保|假擔保|保證交易)"),
    ("third-party payment wording", "keyword", r"(第三方支付|代付|先匯款|先付款)"),
    ("personal-data form hints", "pattern", r"(身分證|銀行帳號|信用卡|cvv|驗證碼|otp|個資)"),
]


def _clean(value: str | None) -> str:
    return str(value or "").strip()


def _truncate(text: str, max_len: int = _MAX_TEXT_LEN) -> str:
    value = text.strip()
    if len(value) <= max_len:
        return value
    return value[: max_len - 3].rstrip() + "..."


def _merge_text(title: str, selected_text: str, visible_text: str) -> str:
    chunks: list[str] = []
    if title:
        chunks.append(f"[title] {title}")
    if selected_text:
        chunks.append(f"[selected] {selected_text}")
    if visible_text:
        chunks.append(f"[visible] {visible_text}")
    return _truncate("\n".join(chunks))


def _detect_platform_hints(url: str, title: str, merged_text: str) -> list[str]:
    source = " ".join([url.lower(), title.lower(), merged_text.lower()])
    hints: list[str] = []
    for label, tokens in _PLATFORM_HINTS.items():
        if any(token.lower() in source for token in tokens):
            hints.append(label)
    return hints


def build_page_analysis_payload(
    url: str,
    title: str | None = None,
    selected_text: str | None = None,
    visible_text: str | None = None,
    meta: dict | None = None,
) -> dict:
    clean_url = _clean(url)
    clean_title = _clean(title)
    clean_selected = _clean(selected_text)
    clean_visible = _clean(visible_text)
    merged_text = _merge_text(clean_title, clean_selected, clean_visible)
    hints = _detect_platform_hints(clean_url, clean_title, merged_text)
    parsed_host = ""
    if clean_url:
        try:
            parsed_host = (urlparse(clean_url).hostname or "").strip().lower()
        except Exception:
            parsed_host = ""

    normalized_meta = dict(meta or {})
    normalized_meta.setdefault("source", "extension")
    normalized_meta["platform_hints"] = hints
    if parsed_host:
        normalized_meta["host"] = parsed_host

    return {
        "text": merged_text,
        "url": clean_url or None,
        "source": "text",
        "context": {
            "page": {
                "title": clean_title,
                "selected_text": clean_selected,
                "visible_text": _truncate(clean_visible, max_len=_MAX_TEXT_LEN),
            },
            "meta": normalized_meta,
        },
    }


def extract_page_signals(
    url: str,
    title: str | None = None,
    selected_text: str | None = None,
    visible_text: str | None = None,
    meta: dict | None = None,
) -> list[dict]:
    del meta
    merged_text = _merge_text(_clean(title), _clean(selected_text), _clean(visible_text))
    source = " ".join([_clean(url), merged_text])
    signals: list[dict[str, Any]] = []
    for label, signal_type, pattern in _PAGE_SIGNAL_RULES:
        if re.search(pattern, source, flags=re.IGNORECASE):
            signals.append(
                {
                    "type": signal_type,
                    "label": label,
                    "score": 0.75,
                    "evidence": label,
                }
            )
    return signals

