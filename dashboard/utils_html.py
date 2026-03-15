from __future__ import annotations

from html import escape
from typing import Any
from urllib.parse import urlparse


def safe_text(value: Any) -> str:
    """Escape arbitrary values for safe HTML rendering."""
    if value is None:
        return ""
    return escape(str(value), quote=True)


def is_safe_http_url(value: Any) -> bool:
    """Allow only absolute http/https URLs for anchor href."""
    if value is None:
        return False
    raw = str(value).strip()
    if not raw:
        return False
    try:
        parsed = urlparse(raw)
    except Exception:
        return False
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)
