import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.models.schemas import AnalyzeRequest
from app.core.config import get_settings
from app.services.agent_router import AgentRouter


def _prepare_memory_seed() -> str:
    os.environ["FEATURE_MEMORY"] = "true"
    os.environ["FEATURE_MEMORY_AUTOSAVE"] = "true"
    os.environ["FEATURE_CALIBRATION"] = "true"
    os.environ["CALIBRATION_MODE"] = "sigmoid"
    os.environ["CALIBRATION_TEMPERATURE"] = "1.5"
    os.environ["MEMORY_SIM_THRESHOLD"] = "0.80"
    os.environ["W_MEMORY"] = "0.08"
    os.environ["MEMORY_STORE_PATH"] = "data/memory/memory.jsonl"
    get_settings.cache_clear()

    from app.agents.memory_store import get_memory_store

    get_memory_store.cache_clear()
    store = get_memory_store()
    if store.store_path.exists():
        store.store_path.unlink()
    get_memory_store.cache_clear()
    store = get_memory_store()
    return store.add_record(
        text=(
            "\u8001\u5e2b\u5e36\u55ae\u4fdd\u8b49\u7372\u522930%\uff0c\u52a0\u5165VIP\u6295\u8cc7\u7fa4\u8acb\u5148\u532f\u6b3e\u5230\u6307\u5b9a\u5e33\u6236\uff0c"
            "\u4eca\u665a23:59\u524d\u5b8c\u6210\u8f49\u5e33\u53ef\u4fdd\u7559\u540d\u984d\u3002"
        ),
        signals={
            "classifier": {
                "label": "investment",
                "score": 93,
                "matched_keywords": ["\u4fdd\u8b49\u7372\u5229", "\u532f\u6b3e", "\u6295\u8cc7\u7fa4"],
            },
            "url_heuristic": {"suspect": True},
        },
        risk_label="investment",
        confidence=0.93,
        metadata={"demo_case": "case_6_seed"},
    )


def _build_cases() -> list[dict[str, AnalyzeRequest]]:
    return [
        {
            "name": "case_1_investment_group",
            "payload": AnalyzeRequest(
                text="\u8001\u5e2b\u5e36\u55ae\u4fdd\u8b49\u7372\u5229 20%\uff0c\u8acb\u5148\u532f\u6b3e\u5230\u6307\u5b9a\u5e33\u865f\u52a0\u5165\u6295\u8cc7\u7fa4\u7d44",
                url="https://vip-investment-top.xyz/login",
                source="text",
            ),
        },
        {
            "name": "case_2_phishing_login",
            "payload": AnalyzeRequest(
                text="\u5e33\u865f\u5f02\u5e38\uff0c\u8acb\u7acb\u5373 login \u9a57\u8b49 OTP \u4ee5\u514d\u51cd\u7d50",
                url="https://secure-login-verify.com/account/login?redirect=https://example.com",
                source="text",
            ),
        },
        {
            "name": "case_3_image_ocr_simulated",
            "payload": AnalyzeRequest(
                text="OCR: \u6295\u8cc7\u6536\u76ca\u622a\u5716 \u3001\u8f49\u5e33\u6210\u529f\uff0c\u9650\u6642\u9ede\u6211\u9818\u53d6\uff0c\u4fdd\u8b49\u7372\u5229",
                url="https://bit.ly/3demo-login",
                source="image",
            ),
        },
        {
            "name": "case_4_fact_check_rumor_hit",
            "payload": AnalyzeRequest(
                text="\u6709\u4eba\u8aaa\u559d\u9e7d\u6c34\u53ef\u4ee5\u9810\u9632\u65b0\u51a0\u80ba\u708e\uff0c\u9019\u662f\u771f\u7684\u55ce\uff1f",
                source="text",
            ),
        },
        {
            "name": "case_5_fact_check_investment_should_not_hit",
            "payload": AnalyzeRequest(
                text="\u6295\u8cc7\u793e\u5718\u8981\u6211\u5148\u532f 2 \u842c\u5143\u4fdd\u8b49\u91d1\uff0c\u9084\u8aaa\u4e00\u9031\u7a69\u8cfa 15%\uff0c\u8acb\u554f\u600e\u9ebc\u5224\u65b7\u98a8\u96aa\uff1f",
                source="text",
            ),
        },
        {
            "name": "case_6_memory_variant",
            "payload": AnalyzeRequest(
                text=(
                    "\u8001\u5e2b\u5e36\u55ae\u4fdd\u8b49\u7372\u522928%\uff0c\u52a0\u5165VIP\u6295\u8cc7\u7fa4\u8acb\u5148\u532f\u6b3e\u5230\u6307\u5b9a\u5e33\u6236\uff0c"
                    "\u4eca\u665a23:50\u524d\u5b8c\u6210\u8f49\u5e33\u53ef\u4fdd\u7559\u540d\u984d\uff0cLine ID: @safe777"
                ),
                source="text",
            ),
        },
    ]


def _render_result(result: object) -> str:
    signals = result.signals if isinstance(result.signals, dict) else {}
    confidence_raw = float(signals.get("confidence_raw", result.confidence) or result.confidence)
    confidence_calibrated = float(signals.get("confidence_calibrated", result.confidence) or result.confidence)
    payload = {
        "event_id": getattr(result, "event_id", ""),
        "risk_label": result.risk_label,
        "confidence": round(result.confidence, 4),
        "confidence_raw": round(confidence_raw, 4),
        "confidence_calibrated": round(confidence_calibrated, 4),
        "confidence_delta": round(confidence_calibrated - confidence_raw, 4),
        "risk_level": result.risk_level,
        "evidence": result.evidence,
        "actions": result.actions,
        "signals": signals,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def main() -> None:
    seed_id = _prepare_memory_seed()
    router = AgentRouter()
    cases = _build_cases()
    print(f"[seed] memory record added: {seed_id}")
    print("-" * 60)
    for idx, case in enumerate(cases, start=1):
        result = router.route(case["payload"])
        title = f"[{idx}] {case['name']}"
        print(title)
        memory_signal = result.signals.get("memory", {}) if isinstance(result.signals, dict) else {}
        if isinstance(memory_signal, dict) and memory_signal:
            memory_summary = {
                "hit": memory_signal.get("hit", False),
                "similarity": memory_signal.get("similarity", 0.0),
                "threshold": memory_signal.get("threshold", 0.0),
                "autosaved": memory_signal.get("autosaved", False),
            }
            print("[memory]", json.dumps(memory_summary, ensure_ascii=False))
        signals = result.signals if isinstance(result.signals, dict) else {}
        raw_conf = float(signals.get("confidence_raw", result.confidence) or result.confidence)
        cal_conf = float(signals.get("confidence_calibrated", result.confidence) or result.confidence)
        print(
            "[calibration]",
            json.dumps(
                {
                    "raw_confidence": round(raw_conf, 4),
                    "calibrated_confidence": round(cal_conf, 4),
                    "confidence_delta": round(cal_conf - raw_conf, 4),
                },
                ensure_ascii=False,
            ),
        )
        print(_render_result(result))
        print("-" * 60)


if __name__ == "__main__":
    main()
