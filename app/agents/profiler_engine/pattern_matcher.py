from __future__ import annotations

import hashlib
import re
from typing import Any
from urllib.parse import urlparse

from app.agents.profiler_engine.schemas import PatternHit, PatternSpec

_URL_RE = re.compile(r"https?://[^\s]+", re.IGNORECASE)
_MONEY_RE = re.compile(r"\b(?:nt\$?|twd|usd|\$)\s?\d[\d,]*(?:\.\d+)?\b", re.IGNORECASE)
_OTP_RE = re.compile(r"\b(?:otp|驗證碼|验证码|one[\s-]?time[\s-]?password)\b", re.IGNORECASE)
_TRANSFER_RE = re.compile(r"(?:匯款|转账|轉帳|轉賬|transfer|wire|deposit|付款|付款碼)", re.IGNORECASE)
_URGENCY_RE = re.compile(r"(?:立刻|馬上|马上|立即|urgent|immediately|today only|限時|最后机会|最後機會)", re.IGNORECASE)
_PROFIT_RE = re.compile(r"(?:保證獲利|保证获利|guaranteed profit|no risk|穩賺不賠|稳赚不赔)", re.IGNORECASE)
_PRIVATE_CHAT_RE = re.compile(r"(?:line|telegram|tg|whatsapp|wechat|私訊|私聊|加賴|加line)", re.IGNORECASE)
_IP_HOST_RE = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")

_SHORTENER_HOSTS = {
    "bit.ly",
    "tinyurl.com",
    "t.co",
    "reurl.cc",
    "ppt.cc",
    "is.gd",
    "goo.gl",
}

_SUSPICIOUS_TLDS = {
    ".xyz",
    ".top",
    ".click",
    ".live",
    ".vip",
    ".shop",
    ".info",
}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _score_from_strength(weight: float, strength: float) -> float:
    return round(max(0.0, min(100.0, weight * max(0.0, min(1.0, strength)))), 4)


def _clip(text: str, limit: int = 160) -> str:
    value = _norm(text)
    if len(value) <= limit:
        return value
    return value[: max(1, limit - 3)] + "..."


def _hash_text(text: str) -> str:
    return hashlib.sha1(_norm(text).lower().encode("utf-8")).hexdigest()


def extract_features(
    *,
    text: str,
    url: str | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    context = context or {}
    normalized_text = _norm(text)
    extracted_urls = _URL_RE.findall(normalized_text)
    if url:
        extracted_urls.insert(0, str(url).strip())
    urls = [candidate for candidate in extracted_urls if candidate]

    hosts: list[str] = []
    path_join: list[str] = []
    for candidate in urls:
        parsed = urlparse(candidate)
        host = (parsed.netloc or "").lower().strip()
        if host.startswith("www."):
            host = host[4:]
        if host:
            hosts.append(host)
        if parsed.path:
            path_join.append(parsed.path.lower())

    has_shortener = any(host in _SHORTENER_HOSTS for host in hosts)
    has_ip_host = any(_IP_HOST_RE.match(host or "") for host in hosts)
    suspicious_tld = any(any(host.endswith(tld) for tld in _SUSPICIOUS_TLDS) for host in hosts)
    official_domain = any(host.endswith(".gov.tw") or host.endswith(".gov") for host in hosts)

    conv_transfer = len(_TRANSFER_RE.findall(normalized_text))
    conv_otp = len(_OTP_RE.findall(normalized_text))
    conv_urgency = len(_URGENCY_RE.findall(normalized_text))
    conv_profit = len(_PROFIT_RE.findall(normalized_text))
    conv_private = len(_PRIVATE_CHAT_RE.findall(normalized_text))
    money_count = len(_MONEY_RE.findall(normalized_text))

    tracker = context.get("tracker", {}) if isinstance(context.get("tracker"), dict) else {}
    tracker_entities = tracker.get("entities", []) if isinstance(tracker.get("entities"), list) else []
    entity_count = len(tracker_entities)
    entity_money_count = 0
    for entity in tracker_entities:
        if isinstance(entity, dict) and str(entity.get("type", "")).upper() == "MONEY":
            entity_money_count += 1

    verifier = context.get("verifier", {}) if isinstance(context.get("verifier"), dict) else {}
    verifier_verdict = verifier.get("verdict", {}) if isinstance(verifier.get("verdict"), dict) else {}
    verifier_label = str(verifier_verdict.get("label", "unknown"))
    verifier_conf = float(verifier_verdict.get("confidence", 0.0) or 0.0)

    sentinel = context.get("sentinel", {}) if isinstance(context.get("sentinel"), dict) else {}
    sentinel_level = str(sentinel.get("risk_level", "low"))
    sentinel_conf = float(sentinel.get("confidence", 0.0) or 0.0)

    return {
        "text_hash": _hash_text(normalized_text),
        "text_length": len(normalized_text),
        "url": {
            "count": len(urls),
            "hosts": hosts,
            "has_shortener": has_shortener,
            "has_ip_host": has_ip_host,
            "suspicious_tld": suspicious_tld,
            "official_domain": official_domain,
            "path_concat": " ".join(path_join),
        },
        "conv": {
            "transfer_request_count": conv_transfer,
            "otp_request_count": conv_otp,
            "urgency_count": conv_urgency,
            "profit_claim_count": conv_profit,
            "private_channel_count": conv_private,
            "money_amount_count": money_count,
        },
        "entity": {
            "count": entity_count,
            "money_amount_count": entity_money_count + money_count,
        },
        "source": {
            "tracker_overall_score": float(tracker.get("overall_score", 0.0) or 0.0),
            "verifier_label": verifier_label,
            "verifier_confidence": verifier_conf,
            "sentinel_risk_level": sentinel_level,
            "sentinel_confidence": sentinel_conf,
        },
    }


def _flatten_features(features: dict[str, Any]) -> dict[str, Any]:
    output: dict[str, Any] = {}

    def walk(prefix: str, value: Any) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                path = f"{prefix}.{key}" if prefix else str(key)
                walk(path, child)
        else:
            output[prefix] = value

    walk("", features)
    return output


def _compare(left: Any, op: str, right: Any) -> bool:
    if op == "eq":
        return left == right
    if op == "ne":
        return left != right
    if op in {">", ">=", "<", "<="}:
        try:
            lf = float(left)
            rf = float(right)
        except Exception:
            return False
        if op == ">":
            return lf > rf
        if op == ">=":
            return lf >= rf
        if op == "<":
            return lf < rf
        return lf <= rf
    if op == "contains":
        if isinstance(left, (list, tuple, set)):
            return right in left
        return str(right).lower() in str(left).lower()
    return False


def match_patterns(
    *,
    patterns: list[PatternSpec],
    text: str,
    url: str | None = None,
    context: dict[str, Any] | None = None,
) -> tuple[list[PatternHit], dict[str, Any]]:
    features = extract_features(text=text, url=url, context=context)
    flat_features = _flatten_features(features)
    compact_text = _norm(text)
    lowered = compact_text.lower()

    hits: list[PatternHit] = []
    for pattern in patterns:
        if not pattern.enabled:
            continue

        matched = False
        strength = 0.0
        snippet = ""
        detail: dict[str, Any] = {}

        if pattern.type == "keyword":
            keywords = [kw.strip() for kw in pattern.keywords if kw.strip()]
            match_words = [kw for kw in keywords if kw.lower() in lowered]
            if match_words:
                matched = True
                strength = min(1.0, len(match_words) / max(1, len(keywords)))
                snippet = _clip(match_words[0])
                detail = {"matched_keywords": match_words[:5]}

        elif pattern.type == "regex":
            if pattern.regex:
                flags = 0
                flags_map = {"i": re.IGNORECASE, "m": re.MULTILINE, "s": re.DOTALL}
                for ch in pattern.regex_flags.lower():
                    flags |= flags_map.get(ch, 0)
                try:
                    m = re.search(pattern.regex, compact_text, flags=flags)
                except re.error:
                    m = None
                if m:
                    matched = True
                    strength = 1.0
                    snippet = _clip(m.group(0))
                    detail = {"regex": pattern.regex}

        else:
            key = (pattern.feature_key or "").strip()
            if key:
                feature_value = flat_features.get(key)
                if _compare(feature_value, pattern.op, pattern.value):
                    matched = True
                    strength = 1.0
                    snippet = _clip(f"{key}={feature_value}")
                    detail = {"feature_key": key, "op": pattern.op, "value": pattern.value, "actual": feature_value}

        if not matched:
            continue

        hits.append(
            PatternHit(
                pattern_id=pattern.id,
                name=pattern.name,
                type=pattern.type,
                category=pattern.category,
                severity=pattern.severity,
                weight=pattern.weight,
                matched=True,
                score=_score_from_strength(pattern.weight, strength),
                snippet=snippet,
                detail=detail,
            )
        )

    pattern_score_total = round(sum(hit.score for hit in hits), 4)
    return hits, {
        "feature_values": features,
        "pattern_score_total": pattern_score_total,
    }
