from __future__ import annotations

import os
import re
from functools import lru_cache
from time import perf_counter
from typing import Any

from app.core.config import get_settings

DEFAULT_TESSERACT_CMD = r"C:/Program Files/Tesseract-OCR/tesseract.exe"
DEFAULT_LANG = "chi_tra+eng"
_CROP_RATIO = 0.12
_SCALE = 4.0
_MORPH_KERNEL = (2, 2)
_MIN_COMPACT_LENGTH = 12
_MIN_MEANINGFUL_RATIO = 0.45
_MIN_CHINESE_RATIO = 0.20
_MIN_ENGLISH_LENGTH = 12

try:
    import cv2
except Exception:
    cv2 = None

try:
    import numpy as np
except Exception:
    np = None

try:
    import pytesseract
except Exception:
    pytesseract = None


def _clean_text(text: str) -> str:
    value = text.replace("\r", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in value.split("\n")]
    value = "\n".join(lines)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()


def _quality_metrics(text: str) -> dict[str, Any]:
    compact = re.sub(r"\s+", "", text or "")
    compact_length = len(compact)
    chinese_count = len(re.findall(r"[\u4e00-\u9fff]", compact))
    english_count = len(re.findall(r"[A-Za-z]", compact))
    digit_count = len(re.findall(r"\d", compact))
    meaningful_count = chinese_count + english_count + digit_count
    meaningful_ratio = (meaningful_count / compact_length) if compact_length > 0 else 0.0
    chinese_ratio = (chinese_count / meaningful_count) if meaningful_count > 0 else 0.0

    quality_flags: list[str] = []
    if compact_length < _MIN_COMPACT_LENGTH:
        quality_flags.append("text_too_short")
    if meaningful_ratio < _MIN_MEANINGFUL_RATIO:
        quality_flags.append("text_too_noisy")
    if chinese_ratio < _MIN_CHINESE_RATIO and english_count < _MIN_ENGLISH_LENGTH:
        quality_flags.append("chinese_ratio_too_low")

    return {
        "compact_length": int(compact_length),
        "chinese_ratio": round(float(chinese_ratio), 4),
        "meaningful_ratio": round(float(meaningful_ratio), 4),
        "chinese_count": int(chinese_count),
        "english_count": int(english_count),
        "digit_count": int(digit_count),
        "quality_flags": quality_flags,
        "low_quality": bool(quality_flags),
    }


def _resolve_engine(configured_engine: str, override_engine: str | None) -> str:
    value = (override_engine or "").strip().lower()
    if value in {"tesseract", "paddle"}:
        return value
    return configured_engine


def _decode_image(image_bytes: bytes) -> Any:
    if cv2 is None or np is None or not image_bytes:
        return None
    try:
        buf = np.frombuffer(image_bytes, dtype=np.uint8)
        return cv2.imdecode(buf, cv2.IMREAD_COLOR)
    except Exception:
        return None


def _prepare_chat_image(image: Any) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    try:
        height, width = image.shape[:2]
    except Exception:
        return None, {"error": "invalid_image"}

    top = int(height * _CROP_RATIO)
    bottom = height - int(height * _CROP_RATIO)
    if bottom - top < 24:
        top = 0
        bottom = height

    cropped = image[top:bottom, :]
    upscaled = cv2.resize(cropped, dsize=None, fx=_SCALE, fy=_SCALE, interpolation=cv2.INTER_CUBIC)
    gray = cv2.cvtColor(upscaled, cv2.COLOR_BGR2GRAY)
    denoised = cv2.medianBlur(gray, 3)
    adaptive = cv2.adaptiveThreshold(
        denoised,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        31,
        9,
    )
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, _MORPH_KERNEL)
    morph = cv2.morphologyEx(adaptive, cv2.MORPH_OPEN, kernel, iterations=1)

    payload = {
        "color": upscaled,
        "gray": gray,
        "adaptive": adaptive,
        "morph": morph,
    }
    debug = {
        "crop_ratio": _CROP_RATIO,
        "scale": _SCALE,
        "orig_width": int(width),
        "orig_height": int(height),
        "crop_top_px": int(top),
        "crop_bottom_px": int(height - bottom),
        "process_steps": [
            "imdecode",
            "crop_top_bottom_12pct",
            "upscale_4x_cubic",
            "gray",
            "adaptive_threshold",
            "morphology_open_denoise",
        ],
    }
    return payload, debug


def _apply_tesseract_env() -> None:
    if pytesseract is None:
        return
    settings = get_settings()
    tesseract_cmd = settings.resolved_tesseract_cmd or DEFAULT_TESSERACT_CMD
    if tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
    tessdata_prefix = settings.resolved_tessdata_prefix
    if tessdata_prefix:
        os.environ["TESSDATA_PREFIX"] = tessdata_prefix


def _extract_tesseract(prep: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    if pytesseract is None:
        return "", {"error": "pytesseract_unavailable"}

    _apply_tesseract_env()
    settings = get_settings()
    lang = settings.resolved_ocr_lang or DEFAULT_LANG
    candidates: list[tuple[str, str]] = []
    for name, image, psm in [
        ("gray_psm6", prep["gray"], 6),
        ("adaptive_psm6", prep["adaptive"], 6),
        ("morph_psm11", prep["morph"], 11),
    ]:
        config = f"--oem 3 --psm {psm}"
        try:
            text = pytesseract.image_to_string(image, lang=lang, config=config)
        except Exception:
            text = ""
        candidates.append((name, _clean_text(text)))

    ranked = sorted(candidates, key=lambda row: len(re.sub(r"\s+", "", row[1])), reverse=True)
    best_name, best_text = ranked[0] if ranked else ("none", "")
    return best_text, {"selected_candidate": best_name}


@lru_cache(maxsize=1)
def _get_paddle() -> Any:
    from paddleocr import PaddleOCR

    return PaddleOCR(use_angle_cls=True, lang="ch", use_gpu=False, show_log=False)


def _extract_paddle(prep: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    try:
        ocr = _get_paddle()
    except Exception as exc:
        return "", {"error": "paddleocr_unavailable", "detail": str(exc)}

    try:
        raw = ocr.ocr(prep["color"], cls=True)
    except Exception as exc:
        return "", {"error": "paddleocr_failed", "detail": str(exc)}

    lines: list[str] = []
    for block in raw or []:
        if not isinstance(block, list):
            continue
        for item in block:
            if not isinstance(item, (list, tuple)) or len(item) < 2:
                continue
            rec = item[1]
            if not isinstance(rec, (list, tuple)) or not rec:
                continue
            line = str(rec[0]).strip()
            if line:
                lines.append(line)
    return _clean_text("\n".join(lines)), {"line_count": len(lines)}


def _estimate_confidence(text: str, metrics: dict[str, Any]) -> float:
    compact_len = int(metrics.get("compact_length", 0) or 0)
    meaningful_ratio = _safe_float(metrics.get("meaningful_ratio", 0.0), 0.0)
    length_factor = min(1.0, compact_len / 40.0)
    confidence = max(0.0, min(1.0, meaningful_ratio * length_factor))
    return round(confidence, 4)


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return default


def extract_text_from_image_bytes(image_bytes: bytes, engine: str | None = None) -> dict[str, Any]:
    started = perf_counter()
    settings = get_settings()
    effective_engine = _resolve_engine(settings.resolved_ocr_engine, engine)
    if not settings.resolved_feature_ocr:
        debug = {
            "engine": effective_engine,
            "boxes": [],
            "processing_time": 0.0,
            "error": "feature_ocr_disabled",
        }
        return {"text": "", "confidence": 0.0, "low_quality": True, "debug": debug}

    if cv2 is None or np is None:
        debug = {
            "engine": effective_engine,
            "boxes": [],
            "processing_time": round(perf_counter() - started, 4),
            "error": "opencv_or_numpy_unavailable",
        }
        return {"text": "", "confidence": 0.0, "low_quality": True, "debug": debug}

    decoded = _decode_image(image_bytes)
    if decoded is None:
        debug = {
            "engine": effective_engine,
            "boxes": [],
            "processing_time": round(perf_counter() - started, 4),
            "error": "decode_failed",
        }
        return {"text": "", "confidence": 0.0, "low_quality": True, "debug": debug}

    prep, prep_debug = _prepare_chat_image(decoded)
    if prep is None:
        debug = {
            "engine": effective_engine,
            "boxes": [],
            "processing_time": round(perf_counter() - started, 4),
            **prep_debug,
        }
        return {"text": "", "confidence": 0.0, "low_quality": True, "debug": debug}

    text = ""
    engine_debug: dict[str, Any] = {}
    if effective_engine == "paddle":
        text, engine_debug = _extract_paddle(prep)
        if engine_debug.get("error"):
            fallback_text, fallback_debug = _extract_tesseract(prep)
            if fallback_text:
                text = fallback_text
            engine_debug.update({"fallback_engine": "tesseract"})
            engine_debug.update({f"fallback_{k}": v for k, v in fallback_debug.items()})
    else:
        text, engine_debug = _extract_tesseract(prep)

    cleaned_text = _clean_text(text)
    quality_metrics = _quality_metrics(cleaned_text)
    confidence = _estimate_confidence(cleaned_text, quality_metrics)
    low_quality = confidence < 0.3

    debug_info = {
        "engine": effective_engine,
        "boxes": [],
        "processing_time": round(perf_counter() - started, 4),
        "details": {
            "configured_engine": settings.resolved_ocr_engine,
            **prep_debug,
            **engine_debug,
            **quality_metrics,
        },
    }
    return {
        "text": cleaned_text,
        "confidence": confidence,
        "low_quality": low_quality,
        "debug": debug_info,
    }
