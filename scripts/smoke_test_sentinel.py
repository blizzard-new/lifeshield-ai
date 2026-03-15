from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.agents.sentinel import run_sentinel
from app.core.config import get_settings
from app.services.variant_tfidf import load_or_build_vectorizer

IMAGE_PATH = ROOT / "test.jpg"


def _clear_caches() -> None:
    get_settings.cache_clear()
    load_or_build_vectorizer.cache_clear()


def _run_case(name: str, env_patch: dict[str, str]) -> dict[str, Any]:
    backup: dict[str, str | None] = {k: os.environ.get(k) for k in env_patch}
    try:
        for key, value in env_patch.items():
            os.environ[key] = value
        _clear_caches()

        image_bytes = IMAGE_PATH.read_bytes() if IMAGE_PATH.exists() else None
        result = run_sentinel(
            text="老師帶單保證獲利，加入投資群先匯款到指定帳號，網址 https://vip-investment-top.xyz/login",
            image_bytes=image_bytes,
            url="https://vip-investment-top.xyz/login",
        )

        signals = result.get("signals", {}) if isinstance(result.get("signals"), dict) else {}
        url_scan = signals.get("url_scan", {}) if isinstance(signals.get("url_scan"), dict) else {}
        ocr = signals.get("ocr", {}) if isinstance(signals.get("ocr"), dict) else {}
        clip = signals.get("clip", {}) if isinstance(signals.get("clip"), dict) else {}
        tfidf = signals.get("tfidf_variant", {}) if isinstance(signals.get("tfidf_variant"), dict) else {}
        labels = clip.get("labels", []) if isinstance(clip.get("labels"), list) else []
        top_label = labels[0].get("label", "") if labels else ""

        row = {
            "case": name,
            "risk_level": result.get("risk_level", "unknown"),
            "confidence": result.get("confidence", 0.0),
            "overall_url": url_scan.get("overall", "unknown"),
            "ocr_len": len(str(ocr.get("text", ""))),
            "clip_top_label": top_label,
            "tfidf_hit": bool(tfidf.get("hit", False)),
        }
        print(row)
        return row
    finally:
        for key, value in backup.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        _clear_caches()


def main() -> None:
    key = os.environ.get("GOOGLE_SAFE_BROWSING_API_KEY", "")
    case_a_env = {
        "FEATURE_SENTINEL": "true",
        "FEATURE_OCR": "true",
        "FEATURE_CLIP": "true",
        "FEATURE_TFIDF_VARIANT": "true",
        "GOOGLE_SAFE_BROWSING_API_KEY": key,
    }
    case_b_env = {
        "FEATURE_SENTINEL": "true",
        "FEATURE_OCR": "true",
        "FEATURE_CLIP": "true",
        "FEATURE_TFIDF_VARIANT": "true",
        "GOOGLE_SAFE_BROWSING_API_KEY": "",
    }
    case_c_env = {
        "FEATURE_SENTINEL": "true",
        "FEATURE_OCR": "false",
        "FEATURE_CLIP": "false",
        "FEATURE_TFIDF_VARIANT": "false",
        "GOOGLE_SAFE_BROWSING_API_KEY": "",
    }

    print("[Case A] full on + key (if key missing, safe browsing auto-degraded)")
    _run_case("case_a_all_on", case_a_env)
    print("[Case B] no safe browsing key")
    _run_case("case_b_no_key", case_b_env)
    print("[Case C] ocr/clip/tfidf off")
    _run_case("case_c_features_off", case_c_env)


if __name__ == "__main__":
    main()
