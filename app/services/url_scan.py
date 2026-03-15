from __future__ import annotations

from typing import Any
from urllib.parse import urlparse
from hashlib import sha256

from app.agents.url_utils import extract_urls
from app.core.config import get_settings
from app.core.redis_cache import get_redis_cache

SAFE_BROWSING_ENDPOINT = "https://safebrowsing.googleapis.com/v4/threatMatches:find"
_SHORTENER_DOMAINS = {"bit.ly", "tinyurl.com", "reurl.cc", "t.co", "rebrand.ly", "is.gd"}
_SUSPICIOUS_TLDS = {".xyz", ".top", ".click", ".work", ".zip", ".mov"}
_PHISHING_KEYWORDS = {"login", "verify", "otp", "secure", "bank", "account", "sign-in", "signin"}


def _heuristic_status(url: str) -> tuple[str, str]:
    try:
        parsed = urlparse(url if "://" in url else f"https://{url}")
    except Exception:
        return "unknown", "url_parse_failed"

    host = (parsed.hostname or "").lower().strip(".")
    path_query = f"{parsed.path}?{parsed.query}".lower()

    flags: list[str] = []
    if host in _SHORTENER_DOMAINS:
        flags.append("shortener_domain")
    if host.startswith("xn--") or ".xn--" in host:
        flags.append("punycode")
    if any(host.endswith(tld) for tld in _SUSPICIOUS_TLDS):
        flags.append("suspicious_tld")
    if any(token in path_query for token in _PHISHING_KEYWORDS):
        flags.append("phishing_keyword")
    if "@" in url:
        flags.append("at_sign")
    if len(url) > 120:
        flags.append("very_long_url")

    if not flags:
        return "safe", "no_suspicious_heuristics"
    if "punycode" in flags or "at_sign" in flags:
        return "malicious", ",".join(flags)
    return "suspicious", ",".join(flags)


def _safe_browsing_scan(urls: list[str], api_key: str, timeout_sec: int) -> dict[str, Any]:
    try:
        import requests
    except Exception:
        return {"ok": False, "error": "requests_unavailable", "matches": {}}

    payload = {
        "client": {"clientId": "lifeshield-ai", "clientVersion": "0.3"},
        "threatInfo": {
            "threatTypes": [
                "MALWARE",
                "SOCIAL_ENGINEERING",
                "UNWANTED_SOFTWARE",
                "POTENTIALLY_HARMFUL_APPLICATION",
            ],
            "platformTypes": ["ANY_PLATFORM"],
            "threatEntryTypes": ["URL"],
            "threatEntries": [{"url": url} for url in urls],
        },
    }

    try:
        response = requests.post(
            f"{SAFE_BROWSING_ENDPOINT}?key={api_key}",
            json=payload,
            timeout=max(1, int(timeout_sec)),
        )
    except requests.RequestException as exc:
        return {"ok": False, "error": f"request_failed:{exc.__class__.__name__}", "matches": {}}

    if response.status_code >= 400:
        return {"ok": False, "error": f"http_{response.status_code}", "matches": {}}

    try:
        body = response.json()
    except ValueError:
        body = {}

    rows = body.get("matches", []) if isinstance(body, dict) else []
    matched: dict[str, str] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        threat = row.get("threat")
        if not isinstance(threat, dict):
            continue
        target_url = str(threat.get("url", "")).strip()
        threat_type = str(row.get("threatType", "")).strip() or "unknown_threat"
        if target_url:
            matched[target_url] = threat_type
    return {"ok": True, "matches": matched}


def scan_urls(text: str | None = None, url: str | None = None) -> dict[str, Any]:
    settings = get_settings()
    if not settings.resolved_feature_url_scan:
        return {"enabled": False, "urls": [], "overall": "unknown", "error": "feature_url_scan_disabled"}

    merged = "\n".join(part for part in [(text or "").strip(), (url or "").strip()] if part)
    urls = extract_urls(merged)
    if url:
        candidate = str(url).strip()
        if candidate and candidate not in urls:
            urls.insert(0, candidate)
    urls = list(dict.fromkeys(urls))

    if not urls:
        return {"enabled": True, "urls": [], "overall": "unknown"}

    cache = get_redis_cache()
    cache_key = sha256(
        "|".join(urls + [settings.resolved_google_safe_browsing_api_key[:8], str(settings.resolved_url_scan_allow_degraded)]).encode(
            "utf-8"
        )
    ).hexdigest()
    cached = cache.get_json("url_scan", cache_key)
    if isinstance(cached, dict):
        cached.setdefault("cache_hit", True)
        return cached

    timeout_sec = settings.resolved_url_scan_timeout_sec
    api_key = settings.resolved_google_safe_browsing_api_key
    allow_degraded = settings.resolved_url_scan_allow_degraded

    output_rows: list[dict[str, str]] = []
    try:
        sb_result = {"ok": False, "error": "safe_browsing_key_missing", "matches": {}}
        if api_key:
            sb_result = _safe_browsing_scan(urls, api_key=api_key, timeout_sec=timeout_sec)

        if sb_result.get("ok", False):
            matched = sb_result.get("matches", {}) if isinstance(sb_result.get("matches"), dict) else {}
            for candidate in urls:
                threat_type = matched.get(candidate)
                if threat_type:
                    output_rows.append(
                        {
                            "url": candidate,
                            "status": "malicious",
                            "vendor": "safe_browsing",
                            "detail": f"threat_type:{threat_type}",
                        }
                    )
                else:
                    status, detail = _heuristic_status(candidate)
                    output_rows.append(
                        {
                            "url": candidate,
                            "status": "safe" if status == "safe" else "suspicious",
                            "vendor": "heuristic",
                            "detail": detail,
                        }
                    )
        else:
            if not allow_degraded:
                return {
                    "enabled": True,
                    "urls": [{"url": candidate, "status": "unknown", "vendor": "safe_browsing", "detail": sb_result.get("error", "unknown_error")} for candidate in urls],
                    "overall": "unknown",
                }
            for candidate in urls:
                status, detail = _heuristic_status(candidate)
                output_rows.append(
                    {
                        "url": candidate,
                        "status": status,
                        "vendor": "heuristic",
                        "detail": detail,
                    }
                )
    except Exception as exc:
        result = {
            "enabled": True,
            "urls": [{"url": candidate, "status": "unknown", "vendor": "heuristic", "detail": f"degraded:{exc.__class__.__name__}"} for candidate in urls],
            "overall": "unknown",
        }
        cache.set_json("url_scan", cache_key, result, ttl_sec=settings.resolved_url_cache_ttl_sec)
        return result

    statuses = [str(row.get("status", "unknown")).lower() for row in output_rows]
    if "malicious" in statuses:
        overall = "malicious"
    elif "suspicious" in statuses:
        overall = "suspicious"
    elif "safe" in statuses and statuses:
        overall = "safe"
    else:
        overall = "unknown"

    result = {
        "enabled": True,
        "urls": output_rows,
        "overall": overall,
    }
    cache.set_json("url_scan", cache_key, result, ttl_sec=settings.resolved_url_cache_ttl_sec)
    return result
