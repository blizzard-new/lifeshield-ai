import json
import os
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import get_settings
from app.models.schemas import AnalyzeRequest
from app.services.agent_router import AgentRouter


def _clear_caches() -> None:
    get_settings.cache_clear()
    try:
        from app.agents.memory_store import get_memory_store

        get_memory_store.cache_clear()
    except Exception:
        pass


def _schema_check(result: Any) -> list[str]:
    required_fields = ["risk_label", "confidence", "risk_level", "evidence", "actions", "signals"]
    errors: list[str] = []
    for field in required_fields:
        if not hasattr(result, field):
            errors.append(f"missing field: {field}")
    if errors:
        return errors

    evidence = getattr(result, "evidence", [])
    risk_level = getattr(result, "risk_level", "low")
    limit = 4 if risk_level == "high" else 3
    if not isinstance(evidence, list):
        errors.append("evidence is not list")
    elif len(evidence) > limit:
        errors.append(f"evidence overflow: {len(evidence)} > {limit} for risk_level={risk_level}")

    signals = getattr(result, "signals", {})
    if not isinstance(signals, dict):
        errors.append("signals is not dict")
        return errors

    raw = float(signals.get("confidence_raw", result.confidence) or 0.0)
    calibrated = float(signals.get("confidence_calibrated", result.confidence) or 0.0)
    if not (0.0 <= raw <= 1.0):
        errors.append(f"confidence_raw out of range: {raw}")
    if not (0.0 <= calibrated <= 1.0):
        errors.append(f"confidence_calibrated out of range: {calibrated}")

    return errors


def _run_case(name: str, env_overrides: dict[str, str]) -> tuple[bool, dict[str, Any]]:
    base_env = {
        "FEATURE_URL_SCAN": "true",
        "FEATURE_URL_HEURISTIC": "true",
        "FEATURE_IMAGE_SIGNAL": "true",
        "FEATURE_FACT_CHECK": "true",
        "FEATURE_NER": "true",
        "FEATURE_WIKI_LOOKUP": "true",
        "FEATURE_COMPANY_REGISTRY": "true",
        "FEATURE_DOMAIN_INTEL": "true",
        "FEATURE_MEMORY": "true",
        "FEATURE_MEMORY_AUTOSAVE": "false",
        "FEATURE_CALIBRATION": "true",
        "CALIBRATION_MODE": "sigmoid",
        "CALIBRATION_TEMPERATURE": "1.5",
        "MEMORY_SIM_THRESHOLD": "0.80",
        "MEMORY_STORE_PATH": f"data/memory/smoke_{name}.jsonl",
    }
    base_env.update(env_overrides)
    for key, value in base_env.items():
        os.environ[key] = value

    _clear_caches()

    try:
        router = AgentRouter()
        request = AnalyzeRequest(
            text="老師帶單保證獲利20%，請先匯款到指定帳號，今晚前完成轉帳。",
            url="https://vip-investment-top.xyz/login",
            source="text",
        )
        result = router.route(request)
    except Exception as exc:
        return False, {"name": name, "error": f"runtime exception: {exc.__class__.__name__}"}

    errors = _schema_check(result)
    signals = result.signals if isinstance(result.signals, dict) else {}
    memory_signal = signals.get("memory", {}) if isinstance(signals.get("memory", {}), dict) else {}
    safe_signal = signals.get("safe_browsing", {}) if isinstance(signals.get("safe_browsing", {}), dict) else {}

    if name == "case_a_all_on":
        if memory_signal.get("enabled") is not True:
            errors.append("memory should be enabled in case A")
    elif name == "case_b_no_safe_key":
        evidence_text = str(safe_signal.get("evidence_text", ""))
        if "skipped" not in evidence_text.lower() and "unavailable" not in evidence_text.lower():
            errors.append("safe browsing should degrade when API key is empty")
    elif name == "case_c_memory_off":
        if memory_signal.get("enabled") is not False:
            errors.append("memory should be disabled in case C")

    detail = {
        "name": name,
        "risk_label": result.risk_label,
        "confidence": round(result.confidence, 4),
        "risk_level": result.risk_level,
        "evidence_count": len(result.evidence),
        "memory_enabled": memory_signal.get("enabled"),
        "memory_hit": memory_signal.get("hit"),
        "confidence_raw": signals.get("confidence_raw"),
        "confidence_calibrated": signals.get("confidence_calibrated"),
        "safe_browsing_status": safe_signal.get("status"),
        "errors": errors,
    }
    return len(errors) == 0, detail


def main() -> None:
    cases = [
        (
            "case_a_all_on",
            {
                "FEATURE_MEMORY": "true",
                "FEATURE_MEMORY_AUTOSAVE": "true",
                "GOOGLE_SAFE_BROWSING_API_KEY": "demo-key-present",
            },
        ),
        (
            "case_b_no_safe_key",
            {
                "FEATURE_MEMORY": "true",
                "FEATURE_MEMORY_AUTOSAVE": "false",
                "GOOGLE_SAFE_BROWSING_API_KEY": "",
            },
        ),
        (
            "case_c_memory_off",
            {
                "FEATURE_MEMORY": "false",
                "FEATURE_MEMORY_AUTOSAVE": "false",
                "GOOGLE_SAFE_BROWSING_API_KEY": "",
            },
        ),
    ]

    results: list[tuple[bool, dict[str, Any]]] = []
    for case_name, env_vars in cases:
        ok, detail = _run_case(case_name, env_vars)
        results.append((ok, detail))
        status = "PASS" if ok else "FAIL"
        print(f"[{status}] {case_name}")
        print(json.dumps(detail, ensure_ascii=False, indent=2))
        print("-" * 60)

    passed = sum(1 for ok, _ in results if ok)
    total = len(results)
    overall = "PASS" if passed == total else "FAIL"
    print(f"[SUMMARY] {overall} ({passed}/{total})")
    if passed != total:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
