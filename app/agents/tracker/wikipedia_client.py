"""Wikipedia REST API client with rate-limit backoff."""
from __future__ import annotations

import time
from typing import Any
from urllib.parse import quote

_TIMEOUT   = 5
_RETRY     = 2
_BACKOFF   = 0.6   # seconds between retries
_RATE_WAIT = 0.3   # polite pause between calls


def _get(url: str, params: dict[str, str] | None = None) -> Any | None:
    try:
        import requests
    except ImportError:
        return None
    for attempt in range(_RETRY):
        try:
            resp = requests.get(url, params=params, timeout=_TIMEOUT,
                                headers={"User-Agent": "LifeShieldAI/1.0"})
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code == 404:
                return None
        except Exception:
            pass
        if attempt < _RETRY - 1:
            time.sleep(_BACKOFF)
    return None


def search_and_summarize(entity_text: str, lang: str = "zh") -> dict[str, Any]:
    """Query Wikipedia summary for an entity.

    Returns:
        {found, title, summary, page_url, extract, confidence}
    """
    base: dict[str, Any] = {
        "found": False, "title": "", "summary": "",
        "page_url": "", "extract": "", "confidence": 0.0,
        "source": "wikipedia",
    }
    target = (entity_text or "").strip()
    if not target:
        return base

    # Step 1 – try direct summary endpoint
    url = f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{quote(target)}"
    data = _get(url)
    time.sleep(_RATE_WAIT)

    if data and data.get("type") != "disambiguation":
        extract = str(data.get("extract", "") or "")
        description = str(data.get("description", "") or "")
        base.update({
            "found":      True,
            "title":      data.get("title", ""),
            "summary":    (extract or description)[:400],
            "extract":    extract[:400],
            "page_url":   data.get("content_urls", {}).get("desktop", {}).get("page", ""),
            "confidence": 0.90,
        })
        return base

    # Step 2 – fallback: OpenSearch via MediaWiki API
    search_url = f"https://{lang}.wikipedia.org/w/api.php"
    search_params = {
        "action": "opensearch", "search": target,
        "limit": "1", "format": "json",
    }
    results = _get(search_url, search_params)
    time.sleep(_RATE_WAIT)

    if results and isinstance(results, list) and len(results) >= 4:
        titles   = results[1] if isinstance(results[1], list) else []
        snippets = results[2] if isinstance(results[2], list) else []
        urls     = results[3] if isinstance(results[3], list) else []
        if titles:
            base.update({
                "found":      True,
                "title":      titles[0],
                "summary":    snippets[0] if snippets else "",
                "page_url":   urls[0] if urls else "",
                "confidence": 0.70,
            })

    return base
