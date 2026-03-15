from __future__ import annotations

import re
import unicodedata

from app.agents.url_utils import URL_RE

_PHONE_TW_MOBILE_RE = re.compile(r"(?:\+?886[-\s]?)?0?9\d{2}[-\s]?\d{3}[-\s]?\d{3}")
_PHONE_TW_LANDLINE_RE = re.compile(r"(?:\+?886[-\s]?)?0\d[-\s]?\d{7,8}")
_BANK_ACCOUNT_RE = re.compile(r"\b\d{10,16}\b|\b\d{3,5}-\d{4,8}-\d{3,5}\b")
_LINE_ID_LABEL_RE = re.compile(r"(?:line[\s_-]*id)\s*[:：]?\s*([a-zA-Z0-9._-]{3,})", re.IGNORECASE)
_LINE_ID_AT_RE = re.compile(r"(?<!\w)@([a-zA-Z0-9._-]{4,})(?!\w)")


def _normalize_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text or "")
    normalized = normalized.replace("\u200b", " ")
    normalized = normalized.lower()
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized.strip()


def redact_pii(text: str) -> str:
    content = _normalize_text(text)
    if not content:
        return ""

    content = URL_RE.sub(" [URL] ", content)
    content = _PHONE_TW_MOBILE_RE.sub("[PHONE]", content)
    content = _PHONE_TW_LANDLINE_RE.sub("[PHONE]", content)
    content = _BANK_ACCOUNT_RE.sub("[ACCOUNT]", content)
    content = _LINE_ID_LABEL_RE.sub("line id: [LINE_ID]", content)
    content = _LINE_ID_AT_RE.sub("@[LINE_ID]", content)

    content = re.sub(r"\s+", " ", content)
    return content.strip()
