from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any


_SCAM_PATTERN_PATH = Path(__file__).resolve().parents[1] / "data" / "scam_patterns_marketplace.json"
_WHITESPACE_RE = re.compile(r"\s+")


def _clean_text(text: str) -> str:
    return _WHITESPACE_RE.sub(" ", text or "").strip()


def _as_str_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    output: list[str] = []
    for item in value:
        text = str(item or "").strip()
        if text:
            output.append(text)
    return output


@lru_cache(maxsize=256)
def _compile_regex(pattern: str) -> re.Pattern[str] | None:
    try:
        return re.compile(pattern, flags=re.IGNORECASE)
    except re.error:
        return None


@lru_cache(maxsize=1)
def _load_marketplace_pattern_payload() -> dict[str, Any]:
    default_payload: dict[str, Any] = {
        "risk_type": "shopping_scam",
        "score_cap": 1.0,
        "patterns": [],
    }
    if not _SCAM_PATTERN_PATH.exists():
        return default_payload

    try:
        raw = _SCAM_PATTERN_PATH.read_text(encoding="utf-8-sig")
        payload = json.loads(raw)
    except Exception:
        return default_payload

    if not isinstance(payload, dict):
        return default_payload

    patterns = payload.get("patterns")
    if not isinstance(patterns, list):
        payload["patterns"] = []

    return payload


def _clip_evidence(value: str, limit: int = 120) -> str:
    evidence = _clean_text(value)
    if len(evidence) <= limit:
        return evidence
    return evidence[: max(1, limit - 3)] + "..."


def _match_keyword_evidence(lowered_text: str, keywords: list[str]) -> str | None:
    for keyword in keywords:
        if keyword.lower() in lowered_text:
            return _clip_evidence(keyword)
    return None


def _match_regex_evidence(text: str, patterns: list[str]) -> str | None:
    for pattern in patterns:
        compiled = _compile_regex(pattern)
        if compiled is None:
            continue
        match = compiled.search(text)
        if match:
            token = match.group(0) or pattern
            return _clip_evidence(token)
    return None


def _match_url_evidence(url: str, url_contains: list[str]) -> str | None:
    lowered_url = url.lower()
    for token in url_contains:
        if token.lower() in lowered_url:
            return _clip_evidence(token)
    return None


def _coerce_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def match_marketplace_scam_patterns(text: str, url: str | None = None) -> dict[str, Any]:
    payload = _load_marketplace_pattern_payload()
    patterns = payload.get("patterns", [])
    if not isinstance(patterns, list):
        patterns = []

    risk_type = str(payload.get("risk_type", "shopping_scam") or "shopping_scam")
    score_cap = _coerce_float(payload.get("score_cap", 1.0), default=1.0)
    if score_cap <= 0.0:
        score_cap = 1.0

    compact_text = _clean_text(text)
    lowered_text = compact_text.lower()
    compact_url = str(url or "").strip()

    matched_patterns: list[dict[str, Any]] = []
    score_total = 0.0

    for row in patterns:
        if not isinstance(row, dict):
            continue

        pattern_id = str(row.get("id", "")).strip()
        label = str(row.get("label", "")).strip()
        weight = _coerce_float(row.get("weight", 0.0), default=0.0)

        if not pattern_id or not label or weight <= 0.0:
            continue

        evidence = _match_keyword_evidence(lowered_text, _as_str_list(row.get("keywords")))
        if evidence is None and compact_text:
            evidence = _match_regex_evidence(compact_text, _as_str_list(row.get("regex")))
        if evidence is None and compact_url:
            evidence = _match_url_evidence(compact_url, _as_str_list(row.get("url_contains")))

        if evidence is None:
            continue

        matched_patterns.append(
            {
                "id": pattern_id,
                "label": label,
                "weight": round(weight, 4),
                "evidence": evidence,
            }
        )
        score_total += weight

    matched_patterns.sort(key=lambda item: float(item.get("weight", 0.0)), reverse=True)
    score = min(score_cap, max(0.0, score_total))

    return {
        "score": round(score, 4),
        "matched_patterns": matched_patterns,
        "risk_type": risk_type,
    }
