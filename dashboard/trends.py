from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import streamlit as st

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_DEFAULT_PATH = _PROJECT_ROOT / "data" / "scam_trends.json"
_MIN_SCORE = 0.25

_TRUSTED_DOMAINS = {
    "165.npa.gov.tw",
    "npa.gov.tw",
    "www.npa.gov.tw",
    "mjib.gov.tw",
    "www.mjib.gov.tw",
    "fsc.gov.tw",
    "www.fsc.gov.tw",
    "mof.gov.tw",
    "www.mof.gov.tw",
    "mol.gov.tw",
    "www.mol.gov.tw",
    "cofacts.tw",
    "www.cofacts.tw",
    "mygopen.com",
    "www.mygopen.com",
    "bot.com.tw",
    "www.bot.com.tw",
}


def _normalize(text: str) -> str:
    content = unicodedata.normalize("NFKC", text or "").lower()
    content = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", content)
    content = re.sub(r"\s+", " ", content).strip()
    return content


def _trusted_links(links: list[str]) -> list[str]:
    output: list[str] = []
    for item in links[:2]:
        value = str(item).strip()
        if not value:
            continue
        try:
            host = (urlparse(value).hostname or "").lower().strip(".")
        except Exception:
            continue
        if host in _TRUSTED_DOMAINS:
            output.append(value)
    return output


def _safe_row(row: dict[str, Any]) -> dict[str, Any] | None:
    required = {"id", "title", "summary", "keywords", "category", "source_links", "updated_at"}
    if not required.issubset(row.keys()):
        return None

    keywords = [str(x).strip() for x in row.get("keywords", []) if str(x).strip()]
    if not keywords:
        return None

    safe_links = _trusted_links([str(x) for x in row.get("source_links", [])])

    payload = {
        "id": str(row.get("id", "")).strip(),
        "title": str(row.get("title", "")).strip(),
        "summary": str(row.get("summary", "")).strip()[:120],
        "keywords": keywords[:12],
        "category": str(row.get("category", "other")).strip().lower() or "other",
        "source_links": safe_links[:2],
        "updated_at": str(row.get("updated_at", "")).strip(),
    }
    if not payload["id"] or not payload["title"]:
        return None
    return payload


@st.cache_data(show_spinner=False)
def load_trends(path: str | Path | None = None) -> list[dict[str, Any]]:
    target = Path(path) if path else _DEFAULT_PATH
    if not target.is_absolute():
        target = _PROJECT_ROOT / target

    if not target.exists():
        return []

    try:
        rows = json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return []

    if not isinstance(rows, list):
        return []

    output: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        safe_row = _safe_row(row)
        if safe_row:
            output.append(safe_row)
    return output


def top_trends(trends: list[dict[str, Any]], top_n: int = 5) -> list[dict[str, Any]]:
    ordered = sorted(trends, key=lambda item: str(item.get("updated_at", "")), reverse=True)
    return ordered[: max(1, top_n)]


def match_trends(text: str, trends: list[dict[str, Any]], top_k: int = 3) -> list[dict[str, Any]]:
    content = _normalize(text)
    if not content:
        return []

    matches: list[dict[str, Any]] = []
    for trend in trends:
        keywords = [str(k).strip() for k in trend.get("keywords", []) if str(k).strip()]
        if not keywords:
            continue

        normalized_keywords = [(_normalize(kw), kw) for kw in keywords]
        hit_keywords: list[str] = []
        for normalized, original in normalized_keywords:
            if normalized and normalized in content:
                hit_keywords.append(original)

        score = len(hit_keywords) / max(1, len(keywords))
        if score < _MIN_SCORE:
            continue

        matches.append(
            {
                **trend,
                "score": round(score, 4),
                "matched_keywords": hit_keywords[:6],
            }
        )

    ordered = sorted(matches, key=lambda item: (float(item.get("score", 0.0)), str(item.get("updated_at", ""))), reverse=True)
    return ordered[: max(1, top_k)]

