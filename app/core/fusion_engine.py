from __future__ import annotations

from typing import Any


DEFAULT_WEIGHTS: dict[str, float] = {
    "sentinel": 0.5,
    "profiler": 0.2,
    "verifier": 0.2,
    "tracker": 0.1,
}


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return default


def _risk_level(score: float) -> str:
    if score >= 0.7:
        return "high"
    if score >= 0.35:
        return "medium"
    return "low"


def _unique(items: list[str], limit: int = 10) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        value = str(item or "").strip()
        if not value or value in seen:
            continue
        seen.add(value)
        out.append(value)
        if len(out) >= limit:
            break
    return out


def _verifier_score(verifier: dict[str, Any]) -> float:
    verdict = verifier.get("verdict", {}) if isinstance(verifier.get("verdict"), dict) else {}
    confidence = _safe_float(verdict.get("confidence", 0.0), 0.0)
    label = str(verdict.get("label", "unknown")).strip().lower()
    if label == "scam":
        return max(0.0, min(1.0, confidence))
    if label == "suspicious":
        return max(0.0, min(1.0, confidence * 0.75))
    if label == "safe":
        return max(0.0, min(1.0, confidence * 0.15))
    return max(0.0, min(1.0, confidence * 0.4))


def combine(
    sentinel: dict[str, Any],
    router: dict[str, Any],
    *,
    weights: dict[str, float] | None = None,
) -> dict[str, Any]:
    profiler = router.get("profiler", {}) if isinstance(router.get("profiler"), dict) else {}
    verifier = router.get("verifier", {}) if isinstance(router.get("verifier"), dict) else {}
    tracker = router.get("tracker", {}) if isinstance(router.get("tracker"), dict) else {}

    w = dict(DEFAULT_WEIGHTS)
    if isinstance(weights, dict):
        for key in DEFAULT_WEIGHTS:
            if key in weights:
                w[key] = max(0.0, _safe_float(weights.get(key, w[key]), w[key]))
    total = sum(w.values()) or 1.0
    w = {k: v / total for k, v in w.items()}

    sentinel_score = max(0.0, min(1.0, _safe_float(sentinel.get("confidence", sentinel.get("score", 0.0)), 0.0)))
    profiler_score = max(0.0, min(1.0, _safe_float(profiler.get("risk_score", 0.0), 0.0) / 100.0))
    verifier_score = _verifier_score(verifier)
    tracker_score = max(0.0, min(1.0, _safe_float(tracker.get("overall_score", 0.0), 0.0) / 100.0))

    risk_score = (
        w["sentinel"] * sentinel_score
        + w["profiler"] * profiler_score
        + w["verifier"] * verifier_score
        + w["tracker"] * tracker_score
    )
    risk_score = max(0.0, min(1.0, risk_score))

    risk_type = str(sentinel.get("risk_label", "social")).strip() or "social"
    profiler_label = str(profiler.get("risk_label", "unknown")).strip().lower()
    verifier_label = str(
        (verifier.get("verdict", {}) if isinstance(verifier.get("verdict"), dict) else {}).get("label", "unknown")
    ).strip().lower()
    if profiler_label in {"scam", "suspicious"} or verifier_label in {"scam", "suspicious"}:
        risk_type = "scam"

    evidence = _unique(
        [
            *[str(item) for item in list(sentinel.get("evidence", []))],
            *[str(item) for item in list(profiler.get("reasons", []))],
            *[str(item) for item in list(verifier.get("reasons", []))],
            *[str(item) for item in list(tracker.get("reasons", []))],
        ]
    )
    signals = _unique(
        [
            f"sentinel={sentinel_score:.3f}",
            f"profiler={profiler_score:.3f}",
            f"verifier={verifier_score:.3f}",
            f"tracker={tracker_score:.3f}",
        ]
    )
    return {
        "risk_score": round(risk_score, 4),
        "risk_level": _risk_level(risk_score),
        "risk_type": risk_type,
        "evidence": evidence,
        "signals": signals,
    }

