"""Web search provider with SerpAPI → Bing → DuckDuckGo fallback."""
from __future__ import annotations

import re
import time
from typing import Any
from urllib.parse import urlparse

_TIMEOUT = 8


def _domain(url: str) -> str:
    try:
        return urlparse(url).netloc.lower().removeprefix("www.")
    except Exception:
        return ""


# ── Provider 1: SerpAPI ───────────────────────────────────────────────────────
def _search_serpapi(query: str, k: int, api_key: str) -> list[dict[str, Any]]:
    try:
        import requests
    except ImportError:
        return []
    params = {
        "q": query, "api_key": api_key,
        "num": str(k), "hl": "zh-tw", "gl": "tw",
    }
    try:
        resp = requests.get("https://serpapi.com/search", params=params, timeout=_TIMEOUT)
        if resp.status_code != 200:
            return []
        data = resp.json()
        results = []
        for item in data.get("organic_results", [])[:k]:
            url = str(item.get("link", ""))
            results.append({
                "url":     url,
                "title":   str(item.get("title", "")),
                "snippet": str(item.get("snippet", "")),
                "domain":  _domain(url),
            })
        return results
    except Exception:
        return []


# ── Provider 2: Bing Web Search API ──────────────────────────────────────────
def _search_bing(query: str, k: int, api_key: str) -> list[dict[str, Any]]:
    try:
        import requests
    except ImportError:
        return []
    headers = {"Ocp-Apim-Subscription-Key": api_key}
    params  = {"q": query, "count": str(k), "mkt": "zh-TW"}
    try:
        resp = requests.get(
            "https://api.bing.microsoft.com/v7.0/search",
            headers=headers, params=params, timeout=_TIMEOUT,
        )
        if resp.status_code != 200:
            return []
        data = resp.json()
        results = []
        for item in data.get("webPages", {}).get("value", [])[:k]:
            url = str(item.get("url", ""))
            results.append({
                "url":     url,
                "title":   str(item.get("name", "")),
                "snippet": str(item.get("snippet", "")),
                "domain":  _domain(url),
            })
        return results
    except Exception:
        return []


# ── Provider 3: DuckDuckGo HTML scrape (no API key needed) ───────────────────
def _search_duckduckgo(query: str, k: int) -> list[dict[str, Any]]:
    try:
        import requests
        from bs4 import BeautifulSoup
    except ImportError:
        return []
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 Chrome/120 Safari/537.36"
        )
    }
    try:
        resp = requests.get(
            "https://html.duckduckgo.com/html/",
            params={"q": query},
            headers=headers,
            timeout=_TIMEOUT,
        )
        if resp.status_code != 200:
            return []
        soup = BeautifulSoup(resp.text, "html.parser")
        results = []
        for item in soup.select(".result")[:k]:
            title_tag   = item.select_one(".result__title a")
            snippet_tag = item.select_one(".result__snippet")
            url_tag     = item.select_one(".result__url")
            if not title_tag:
                continue
            raw_url = title_tag.get("href", "")
            # DDG wraps URLs – extract the real uddg= param
            m = re.search(r"uddg=([^&]+)", raw_url)
            from urllib.parse import unquote
            url = unquote(m.group(1)) if m else raw_url
            snippet = snippet_tag.get_text(" ", strip=True) if snippet_tag else ""
            results.append({
                "url":     url,
                "title":   title_tag.get_text(strip=True),
                "snippet": snippet,
                "domain":  _domain(url),
            })
        time.sleep(1.5)  # be polite to DDG
        return results
    except Exception:
        return []


# ── Public interface ──────────────────────────────────────────────────────────
def search(query: str, k: int = 5) -> list[dict[str, Any]]:
    """Search the web. Tries SerpAPI → Bing → DuckDuckGo."""
    from app.core.config import get_settings
    settings   = get_settings()
    serpapi_key = settings.resolved_serpapi_key
    bing_key    = settings.resolved_bing_key

    if serpapi_key:
        results = _search_serpapi(query, k, serpapi_key)
        if results:
            return results

    if bing_key:
        results = _search_bing(query, k, bing_key)
        if results:
            return results

    return _search_duckduckgo(query, k)
