from __future__ import annotations

from functools import lru_cache
from io import BytesIO
from typing import Any

from app.core.config import get_settings

_PROMPTS = [
    "這是一張一般生活照片",
    "這是一張詐騙對話截圖",
    "這是一張投資保證獲利邀約截圖",
    "這是一張借錢求助訊息截圖",
    "這是一張假客服取消分期截圖",
    "這是一張銀行通知釣魚訊息截圖",
    "這是一張交友誘導投資截圖",
    "這是一張求職詐騙截圖",
]

_HIGH_RISK_LABELS = {
    "這是一張詐騙對話截圖",
    "這是一張投資保證獲利邀約截圖",
    "這是一張借錢求助訊息截圖",
    "這是一張假客服取消分期截圖",
    "這是一張銀行通知釣魚訊息截圖",
    "這是一張交友誘導投資截圖",
    "這是一張求職詐騙截圖",
}


@lru_cache(maxsize=1)
def _get_clip_components() -> tuple[Any, Any, Any]:
    from transformers import CLIPModel, CLIPProcessor

    try:
        import torch
    except Exception:
        torch = None

    model = CLIPModel.from_pretrained("openai/clip-vit-base-patch32")
    processor = CLIPProcessor.from_pretrained("openai/clip-vit-base-patch32")
    return model, processor, torch


def analyze_image_semantics(image_bytes: bytes) -> dict[str, Any]:
    settings = get_settings()
    if not settings.resolved_feature_clip:
        return {
            "enabled": False,
            "labels": [],
            "risk_hint": "low",
            "reason": "feature_clip_disabled",
        }

    if not image_bytes:
        return {
            "enabled": True,
            "labels": [],
            "risk_hint": "low",
            "reason": "no_image_bytes",
        }

    try:
        from PIL import Image
    except Exception:
        return {
            "enabled": False,
            "labels": [],
            "risk_hint": "low",
            "reason": "pillow_unavailable",
        }

    try:
        image = Image.open(BytesIO(image_bytes)).convert("RGB")
    except Exception:
        return {
            "enabled": True,
            "labels": [],
            "risk_hint": "low",
            "reason": "invalid_image_bytes",
        }

    try:
        model, processor, torch = _get_clip_components()
    except Exception as exc:
        return {
            "enabled": False,
            "labels": [],
            "risk_hint": "low",
            "reason": f"clip_unavailable:{exc.__class__.__name__}",
        }

    try:
        inputs = processor(text=_PROMPTS, images=image, return_tensors="pt", padding=True)
        if torch is not None:
            with torch.no_grad():
                logits = model(**inputs).logits_per_image[0]
                probs = logits.softmax(dim=0).tolist()
        else:
            logits = model(**inputs).logits_per_image[0]
            probs = logits.softmax(dim=0).tolist()
    except Exception as exc:
        return {
            "enabled": True,
            "labels": [],
            "risk_hint": "low",
            "reason": f"clip_inference_failed:{exc.__class__.__name__}",
        }

    pairs = list(zip(_PROMPTS, probs))
    ranked = sorted(pairs, key=lambda row: float(row[1]), reverse=True)[:3]
    labels = [{"label": label, "score": round(float(score), 4)} for label, score in ranked]

    THRESHOLD_HIGH = 0.28
    THRESHOLD_MEDIUM = 0.18

    top_label = ranked[0][0] if ranked else ""
    top_score = float(ranked[0][1]) if ranked else 0.0
    if top_score >= THRESHOLD_HIGH and top_label in _HIGH_RISK_LABELS:
        risk_hint = "high"
        reason = f"high_risk_label:{top_label}"
    elif top_score >= THRESHOLD_MEDIUM:
        risk_hint = "medium"
        reason = f"possible_risk_label:{top_label}"
    else:
        risk_hint = "low"
        reason = "no_strong_risk_signal"

    return {
        "enabled": True,
        "labels": labels,
        "risk_hint": risk_hint,
        "reason": reason,
        "threshold_high": THRESHOLD_HIGH,
        "threshold_medium": THRESHOLD_MEDIUM,
    }

