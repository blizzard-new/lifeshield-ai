from urllib.parse import quote


def lookup_wikipedia(entity: str, lang: str = "zh") -> dict[str, object]:
    target = (entity or "").strip()
    base = {
        "found": False,
        "title": "",
        "summary": "",
        "url": "",
        "evidence_text": "",
    }
    if not target:
        return base

    try:
        import requests
    except Exception:
        base["evidence_text"] = "Wiki lookup unavailable: requests is not installed."
        return base

    endpoint = f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{quote(target)}"
    try:
        response = requests.get(endpoint, timeout=4)
    except requests.RequestException:
        base["evidence_text"] = f"Wiki lookup unavailable for `{target}`."
        return base

    if response.status_code != 200:
        return base

    try:
        payload = response.json()
    except ValueError:
        return base

    if not isinstance(payload, dict):
        return base

    title = str(payload.get("title", "")).strip()
    summary = str(payload.get("extract", "")).strip()
    page_url = str(payload.get("content_urls", {}).get("desktop", {}).get("page", "")).strip()

    if not title or not summary:
        return base

    base["found"] = True
    base["title"] = title
    base["summary"] = summary[:220]
    base["url"] = page_url
    base["evidence_text"] = f"Wiki lookup: found public entry `{title}`."
    return base
