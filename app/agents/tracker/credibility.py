"""Source credibility scorer."""
from __future__ import annotations

import re
from urllib.parse import urlparse

# High-trust domains / patterns
_TRUSTED_EXACT = {
    "wikipedia.org", "wikidata.org",
    "gov.tw", "npa.gov.tw", "165.npa.gov.tw", "moj.gov.tw",
    "gcis.nat.gov.tw", "data.gcis.nat.gov.tw",
    "cdc.gov.tw", "moi.gov.tw",
    "reuters.com", "apnews.com", "bbc.com", "bbc.co.uk",
    "cna.com.tw", "udn.com", "chinatimes.com",
    "cofacts.tw", "tfc-taiwan.org.tw",
}
_TRUSTED_TLDS  = {".gov", ".edu", ".gov.tw", ".edu.tw"}

# Low-trust signals
_SHORTENER_DOMAINS = {
    "bit.ly", "tinyurl.com", "t.co", "reurl.cc",
    "lihi1.com", "ppt.cc", "is.gd", "cutt.ly",
}
_SUSPICIOUS_TLDS = {
    ".top", ".xyz", ".tk", ".cf", ".ml", ".gq", ".rest", ".click", ".zip",
}
_CONTENT_FARM_KW = [
    "驚!", "不轉不行", "秒懂", "震驚", "狂讚", "必轉",
    "你知道嗎", "內幕", "曝光", "獨家",
]
_IP_RE = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")


def _tld_of(domain: str) -> str:
    parts = domain.lower().split(".")
    if len(parts) >= 3 and parts[-2] in {"gov", "edu", "com", "org", "net"}:
        return f".{parts[-2]}.{parts[-1]}"
    return f".{parts[-1]}" if parts else ""


def score_source(
    domain: str,
    url: str,
    snippet: str,
    signals: dict[str, object] | None = None,
) -> tuple[float, list[str]]:
    """Return (score 0-100, reasons[]).

    score ≥ 70: high credibility
    score 40-69: medium
    score < 40: low / suspicious
    """
    score:   float        = 50.0
    reasons: list[str]    = []
    d = domain.lower().removeprefix("www.")
    tld = _tld_of(d)

    # ── Positive signals ──────────────────────────────────────────────────────
    if any(d == td or d.endswith("." + td) for td in _TRUSTED_EXACT):
        score += 35
        reasons.append(f"trusted_domain:{d}")

    elif tld in _TRUSTED_TLDS:
        score += 25
        reasons.append(f"trusted_tld:{tld}")

    if url.startswith("https://"):
        score += 5
        reasons.append("https")

    # Wikipedia / Wikidata bonus
    if "wikipedia.org" in d or "wikidata.org" in d:
        score += 10
        reasons.append("wiki_source")

    # multi-source consistency from signals dict
    if signals:
        consistent = int(signals.get("wiki_hit", 0)) + int(signals.get("wikidata_hit", 0))
        if consistent >= 2:
            score += 10
            reasons.append("multi_source_consistent")

    # ── Negative signals ─────────────────────────────────────────────────────
    if d in _SHORTENER_DOMAINS:
        score -= 20
        reasons.append("url_shortener")

    if tld in _SUSPICIOUS_TLDS:
        score -= 15
        reasons.append(f"suspicious_tld:{tld}")

    if _IP_RE.match(d):
        score -= 20
        reasons.append("ip_address_host")

    if not url.startswith("https://"):
        score -= 5
        reasons.append("no_https")

    snip_lower = (snippet or "").lower()
    farm_hits = [kw for kw in _CONTENT_FARM_KW if kw in snip_lower]
    if farm_hits:
        score -= 10
        reasons.append(f"content_farm_keywords:{','.join(farm_hits[:2])}")

    # ── Clamp ────────────────────────────────────────────────────────────────
    score = max(0.0, min(100.0, score))
    return round(score, 1), reasons
