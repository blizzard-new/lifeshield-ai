import re
from urllib.parse import parse_qs, urlparse

from app.agents.url_utils import extract_urls, host_from_url

SUSPICIOUS_TLDS = {
    "top",
    "xyz",
    "zip",
    "click",
    "gq",
    "tk",
    "cf",
    "ml",
    "rest",
    "quest",
}
SHORTENER_HOSTS = {
    "bit.ly",
    "tinyurl.com",
    "t.co",
    "reurl.cc",
    "lihi1.com",
    "ppt.cc",
    "shorturl.at",
    "is.gd",
    "cutt.ly",
}
LOGIN_KEYWORDS = ("login", "signin", "verify", "account", "bank", "password", "otp")
IP_HOST_RE = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")


def _extract_url_flags(url: str) -> dict[str, bool]:
    host = host_from_url(url)
    parsed = urlparse(url if "://" in url else f"https://{url}")
    query = (parsed.query or "").lower()
    path = (parsed.path or "").lower()
    lowered = url.lower()
    host_labels = host.split(".")
    tld = host_labels[-1] if host_labels else ""
    redirect_keys = {"redirect", "url", "target", "next", "dest", "continue"}
    query_map = parse_qs(query, keep_blank_values=True)

    has_redirect_key = any(key in query_map for key in redirect_keys)
    has_redirect_value = any("http" in value for values in query_map.values() for value in values)
    has_redirect = has_redirect_key or has_redirect_value or "%2f%2f" in query

    shortener = host in SHORTENER_HOSTS or any(host.endswith(f".{item}") for item in SHORTENER_HOSTS)
    login_kw = any(token in lowered or token in path for token in LOGIN_KEYWORDS)

    return {
        "has_ip_in_host": bool(host and IP_HOST_RE.fullmatch(host)),
        "has_suspicious_tld": bool(tld and tld in SUSPICIOUS_TLDS),
        "has_punycode": "xn--" in host,
        "too_long": len(url) >= 120,
        "has_at_sign": "@" in url,
        "has_redirect": has_redirect,
        "has_shortener": shortener,
        "has_login_keywords": login_kw,
    }


def analyze_url_signals(text_or_url: str) -> dict[str, object]:
    urls = extract_urls(text_or_url or "")
    aggregate = {
        "has_ip_in_host": False,
        "has_suspicious_tld": False,
        "has_punycode": False,
        "too_long": False,
        "has_at_sign": False,
        "has_redirect": False,
        "has_shortener": False,
        "has_login_keywords": False,
    }
    for url in urls:
        flags = _extract_url_flags(url)
        for key, value in flags.items():
            aggregate[key] = bool(aggregate[key] or value)

    true_flags = [key for key, value in aggregate.items() if value]
    suspect = len(true_flags) >= 2 or any(
        aggregate[key] for key in ("has_ip_in_host", "has_punycode", "has_at_sign")
    )

    if not urls:
        summary = "URL heuristic: no URL found."
    elif suspect:
        summary = "URL heuristic: possible phishing pattern (not a blacklist hit)."
    else:
        summary = "URL heuristic: no strong suspicious pattern."

    return {
        "suspect": bool(suspect),
        "flags": aggregate,
        "triggered_flags": true_flags,
        "url_count": len(urls),
        "urls": urls[:5],
        "summary": summary,
    }
