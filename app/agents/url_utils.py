import re
from urllib.parse import urlparse

URL_RE = re.compile(r"https?://[^\s]+|www\.[^\s]+", re.IGNORECASE)
DOMAIN_RE = re.compile(r"\b(?:[a-z0-9-]+\.)+[a-z]{2,24}\b", re.IGNORECASE)


def _clean_url(raw: str) -> str:
    value = (raw or "").strip().strip(".,;:()[]{}<>\"'")
    if value.lower().startswith("www."):
        return f"https://{value}"
    return value


def extract_urls(text: str) -> list[str]:
    content = text or ""
    output: list[str] = []
    seen: set[str] = set()
    for raw in URL_RE.findall(content):
        normalized = _clean_url(raw)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        output.append(normalized)
    return output


def host_from_url(url: str) -> str:
    if not url:
        return ""
    try:
        parsed = urlparse(url if "://" in url else f"https://{url}")
    except Exception:
        return ""
    host = (parsed.hostname or "").strip().lower().strip(".")
    return host[4:] if host.startswith("www.") else host


def extract_domains(text: str) -> list[str]:
    output: list[str] = []
    seen: set[str] = set()

    for url in extract_urls(text):
        host = host_from_url(url)
        if host and host not in seen:
            seen.add(host)
            output.append(host)

    for raw in DOMAIN_RE.findall(text or ""):
        host = raw.lower().strip(".")
        if host.startswith("www."):
            host = host[4:]
        if host and host not in seen:
            seen.add(host)
            output.append(host)
    return output
