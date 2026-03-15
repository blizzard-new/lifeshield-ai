from difflib import SequenceMatcher

from app.agents.url_utils import extract_domains

SHORTENER_DOMAINS = {
    "bit.ly",
    "tinyurl.com",
    "t.co",
    "reurl.cc",
    "lihi1.com",
    "ppt.cc",
    "is.gd",
    "cutt.ly",
}
POPULAR_DOMAINS = {
    "google.com",
    "facebook.com",
    "line.me",
    "instagram.com",
    "youtube.com",
    "apple.com",
    "microsoft.com",
    "yahoo.com",
    "shopee.tw",
}


def _base_label(domain: str) -> str:
    labels = (domain or "").split(".")
    if len(labels) < 2:
        return domain
    return labels[-2]


def analyze_domain_intel(text: str, url: str | None = None) -> dict[str, object]:
    merged = "\n".join([part for part in [text or "", url or ""] if part])
    domains = extract_domains(merged)
    shorteners = [d for d in domains if d in SHORTENER_DOMAINS or any(d.endswith(f".{s}") for s in SHORTENER_DOMAINS)]

    typo_targets: list[str] = []
    for domain in domains:
        label = _base_label(domain)
        if len(label) < 4:
            continue
        for ref in POPULAR_DOMAINS:
            ref_label = _base_label(ref)
            ratio = SequenceMatcher(None, label, ref_label).ratio()
            if label != ref_label and ratio >= 0.84 and label[0] == ref_label[0]:
                typo_targets.append(f"{domain}->{ref}")
                break

    typo_targets = sorted(set(typo_targets))
    suspect = bool(shorteners or typo_targets)

    if not domains:
        evidence = "Domain intel: no domain extracted."
    elif suspect:
        parts: list[str] = []
        if shorteners:
            parts.append(f"shortener({len(shorteners)})")
        if typo_targets:
            parts.append(f"typosquat({len(typo_targets)})")
        evidence = "Domain intel: suspicious domain patterns: " + ", ".join(parts)
    else:
        evidence = "Domain intel: no obvious shortener/typosquat signal."

    return {
        "domains": domains[:10],
        "shortener_domains": shorteners[:10],
        "typo_targets": typo_targets[:10],
        "suspect": suspect,
        "evidence_text": evidence,
    }
