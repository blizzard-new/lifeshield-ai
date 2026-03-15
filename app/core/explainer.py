from __future__ import annotations

from typing import Any


def explain_decision(result: dict[str, Any]) -> dict[str, list[str]]:
    reasons: list[str] = []

    agents = result.get("agents", {}) if isinstance(result.get("agents"), dict) else {}
    sentinel = agents.get("sentinel", {}) if isinstance(agents.get("sentinel"), dict) else {}
    signals = sentinel.get("signals", {}) if isinstance(sentinel.get("signals"), dict) else {}

    classifier = signals.get("classifier", {}) if isinstance(signals.get("classifier"), dict) else {}
    matched_keywords = (
        classifier.get("matched_keywords", [])
        if isinstance(classifier.get("matched_keywords"), list)
        else []
    )
    investment_keywords = {"投資", "獲利", "保證獲利", "入金", "匯款", "vip", "roi"}
    if any(str(k).lower() in {kw.lower() for kw in investment_keywords} for k in matched_keywords):
        reasons.append("Suspicious investment keyword detected")

    url_scan = signals.get("url_scan", {}) if isinstance(signals.get("url_scan"), dict) else {}
    overall = str(url_scan.get("overall", "unknown")).lower()
    if overall == "malicious":
        reasons.append("Domain flagged by SafeBrowsing")
    elif overall == "suspicious":
        reasons.append("URL heuristics indicate suspicious domain pattern")

    verifier = agents.get("verifier", {}) if isinstance(agents.get("verifier"), dict) else {}
    verdict = verifier.get("verdict", {}) if isinstance(verifier.get("verdict"), dict) else {}
    verifier_label = str(verdict.get("label", "unknown")).lower()
    if verifier_label in {"scam", "suspicious"}:
        reasons.append("Fact-check mismatch")

    image_signal = signals.get("image_signal_agent", {}) if isinstance(signals.get("image_signal_agent"), dict) else {}
    if float(image_signal.get("image_risk_score", 0.0) or 0.0) >= 0.4:
        reasons.append("Risky image/OCR signals detected")

    if not reasons:
        reasons.append("No high-risk signal exceeded explanation threshold")

    return {"reason": reasons[:5]}

