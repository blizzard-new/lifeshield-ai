from __future__ import annotations

from typing import Any

from app.core.config import get_settings
from app.services.url_scan import scan_urls


def scan_url(url: str) -> dict[str, Any]:
    settings = get_settings()
    has_key = bool(settings.resolved_google_safe_browsing_api_key)
    result = scan_urls(url=url)
    urls = result.get("urls", []) if isinstance(result.get("urls"), list) else []
    malicious_rows = [row for row in urls if str(row.get("status", "")).lower() == "malicious"]
    suspicious_rows = [row for row in urls if str(row.get("status", "")).lower() == "suspicious"]

    if malicious_rows:
        evidence = "Safe Browsing/heuristic: malicious URL detected."
    elif suspicious_rows:
        if not has_key:
            evidence = "Safe Browsing: skipped (GOOGLE_SAFE_BROWSING_API_KEY not configured). Heuristic found suspicious patterns."
        else:
            evidence = "URL scan: suspicious URL patterns detected."
    elif urls:
        if not has_key:
            evidence = "Safe Browsing: skipped (GOOGLE_SAFE_BROWSING_API_KEY not configured). Heuristic found no malicious pattern."
        else:
            evidence = "URL scan: no malicious signal detected."
    else:
        evidence = "URL scan: no URL provided."

    threat_types = sorted({str(row.get("detail", "")) for row in malicious_rows if str(row.get("detail", "")).strip()})
    matched_url = str(malicious_rows[0].get("url", "")) if malicious_rows else ""

    output: dict[str, Any] = {
        "is_malicious": bool(malicious_rows),
        "threat_types": threat_types,
        "matched_url": matched_url,
        "evidence_text": evidence,
        "status": "ok" if result.get("enabled", False) and has_key else "skipped",
        "enabled": bool(result.get("enabled", False)),
        "urls": urls,
        "overall": result.get("overall", "unknown"),
    }
    if "error" in result:
        output["error"] = result["error"]
    return output
