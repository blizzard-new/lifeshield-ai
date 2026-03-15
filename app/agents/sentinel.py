from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.agents.context_booster import detect_context_keywords
from app.agents.url_utils import extract_urls
from app.core.config import get_settings
from app.models.schemas import RiskType
from app.services.classifier import RiskClassifier
from app.services.clip_guard import analyze_image_semantics
from app.services.ocr_pipeline import extract_text_from_image_bytes
from app.services.url_scan import scan_urls
from app.services.variant_tfidf import variant_match_score

_PROJECT_ROOT = Path(__file__).resolve().parents[2]

_LEVEL_ORDER = {"low": 0, "medium": 1, "high": 2}

_OCR_HIGH_RISK_KEYWORDS = ["投資群", "保證獲利", "匯款", "客服", "otp", "驗證碼", "入金", "老師帶單"]

_ACTION_MAP: dict[str, list[str]] = {
    "investment": [
        "先停止匯款與加碼，避免任何私下金流。",
        "改用官方牌照資訊查驗平台與公司背景。",
        "保留對話、收款帳戶與網址，必要時通報 165。",
    ],
    "phishing": [
        "不要點連結、不要輸入帳密與 OTP。",
        "改用官方 App 或官網手動登入。",
        "若已操作，立即改密碼並聯繫官方客服。",
    ],
    "job": [
        "拒絕任何保證金、訓練費、設備費要求。",
        "透過公司官網與勞動部資訊查證職缺。",
        "避免先提供證件或金融帳戶資料。",
    ],
    "social": [
        "先用第二管道驗證對方真實身份。",
        "涉及借款或轉帳先暫停並與家人確認。",
        "保留紀錄並向 165 反詐騙專線詢問。",
    ],
    "scam": [
        "立即停止互動，不要再提供任何資料。",
        "保留對話、電話、網址與金流紀錄。",
        "盡快通報 165 與相關平台客服。",
    ],
    "fake_news": [
        "先不要轉傳，改向官方來源查證。",
        "比對至少兩個可信來源內容。",
        "若涉及金流或個資，先視為高風險。",
    ],
}


def _summary_sentence(risk_level: str, risk_label: str) -> str:
    if risk_level == "high":
        return f"此內容疑似{risk_label}詐騙，高風險，請立即停止金流與帳密操作。"
    if risk_level == "medium":
        return f"此內容存在可疑{risk_label}風險，建議先查證再行動。"
    return "目前未見明顯高風險訊號，但仍建議保持警覺並持續查證。"


def _risk_level_from_classifier(risk_label: str, confidence: float) -> str:
    if risk_label in {"investment", "phishing", "scam"} and confidence >= 0.65:
        return "high"
    if confidence >= 0.80:
        return "high"
    if confidence >= 0.50:
        return "medium"
    return "low"


def _upgrade_level(level: str, steps: int = 1) -> str:
    current = max(0, min(2, _LEVEL_ORDER.get(level, 0) + max(0, steps)))
    for name, score in _LEVEL_ORDER.items():
        if score == current:
            return name
    return "high"


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _level_confidence(level: str) -> float:
    if level == "high":
        return 0.92
    if level == "medium":
        return 0.65
    return 0.25


def _url_confidence(url_result: dict[str, Any]) -> float:
    overall = str(url_result.get("overall", "unknown")).lower()
    if overall == "malicious":
        return 1.0
    if overall == "suspicious":
        return 0.75
    if overall == "safe":
        return 0.20
    return 0.50


def _clip_confidence(clip_result: dict[str, Any]) -> float:
    labels = clip_result.get("labels", []) if isinstance(clip_result.get("labels"), list) else []
    top = _safe_float(labels[0].get("score", 0.0), 0.0) if labels else 0.0
    hint = str(clip_result.get("risk_hint", "low")).lower()
    if hint == "high":
        return max(0.85, top)
    if hint == "medium":
        return max(0.60, top)
    return max(0.10, top)


def _load_variant_corpus() -> list[str]:
    corpus: list[str] = []
    path = _PROJECT_ROOT / "data" / "scam_trends.json"
    if path.exists():
        try:
            rows = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            rows = []
        if isinstance(rows, list):
            for row in rows:
                if not isinstance(row, dict):
                    continue
                title = str(row.get("title", "")).strip()
                summary = str(row.get("summary", "")).strip()
                keywords = row.get("keywords", []) if isinstance(row.get("keywords"), list) else []
                keyword_text = " ".join(str(item).strip() for item in keywords if str(item).strip())
                text = " ".join([title, summary, keyword_text]).strip()
                if text:
                    corpus.append(text)
    corpus.extend(
        [
            "老師帶單 保證獲利 投資群 先匯款",
            "帳號異常 請立即登入 驗證 OTP",
            "高薪兼職 先繳保證金 才能上工",
            "交友 導流到投資平台 要求入金",
            "假客服 取消分期 要求操作 ATM",
        ]
    )
    deduped: list[str] = []
    seen: set[str] = set()
    for item in corpus:
        value = item.strip()
        if value and value not in seen:
            seen.add(value)
            deduped.append(value)
    return deduped


def _contains_ocr_risk_keywords(ocr_text: str) -> bool:
    lowered = (ocr_text or "").lower()
    return any(keyword.lower() in lowered for keyword in _OCR_HIGH_RISK_KEYWORDS)


_CLASSIFIER = RiskClassifier()


def run_sentinel(text: str | None, image_bytes: bytes | None, url: str | None) -> dict[str, Any]:
    settings = get_settings()
    raw_text = (text or "").strip()
    normalized_url = (url or "").strip()
    if not normalized_url:
        extracted = extract_urls(raw_text)
        normalized_url = extracted[0] if extracted else ""

    classifier_result = _CLASSIFIER.classify(raw_text, url=normalized_url or None)
    risk_label: RiskType = classifier_result.risk_type
    classifier_conf = max(0.0, min(1.0, classifier_result.risk_score / 100.0))
    risk_level = _risk_level_from_classifier(risk_label, classifier_conf)

    if not settings.resolved_feature_sentinel:
        actions = _ACTION_MAP.get(risk_label, _ACTION_MAP["social"])[:3]
        return {
            "risk_level": risk_level,
            "risk_label": risk_label,
            "confidence": round(classifier_conf, 4),
            "signals": {
                "classifier": {
                    "enabled": True,
                    "label": risk_label,
                    "confidence": round(classifier_conf, 4),
                    "score": int(round(classifier_conf * 100)),
                    "matched_keywords": classifier_result.matched_keywords[:8],
                    "reason_signals": classifier_result.reason_signals[:5],
                }
            },
            "summary": _summary_sentence(risk_level=risk_level, risk_label=risk_label),
            "evidence": ["Sentinel disabled, classifier result only."],
            "actions": actions,
        }

    signals: dict[str, Any] = {
        "classifier": {
            "enabled": True,
            "label": risk_label,
            "confidence": round(classifier_conf, 4),
            "score": int(round(classifier_conf * 100)),
            "matched_keywords": classifier_result.matched_keywords[:8],
            "reason_signals": classifier_result.reason_signals[:5],
        }
    }
    evidence: list[str] = []

    # URL scan
    try:
        url_scan_result = scan_urls(text=raw_text, url=normalized_url or None)
    except Exception as exc:
        url_scan_result = {"enabled": True, "urls": [], "overall": "unknown", "error": f"url_scan_failed:{exc.__class__.__name__}"}
    signals["url_scan"] = url_scan_result
    url_overall = str(url_scan_result.get("overall", "unknown")).lower()
    if url_overall == "malicious":
        risk_level = "high"
        evidence.append("URL 掃描命中惡意連結。")
    elif url_overall == "suspicious":
        evidence.append("URL 掃描偵測到可疑連結特徵。")

    # OCR
    ocr_text = ""
    ocr_result: dict[str, Any] = {
        "text": "",
        "confidence": 0.0,
        "low_quality": True,
        "debug": {"engine": settings.resolved_ocr_engine, "boxes": [], "processing_time": 0.0},
    }
    if image_bytes:
        try:
            ocr_result = extract_text_from_image_bytes(image_bytes)
            ocr_text = str(ocr_result.get("text", ""))
        except Exception as exc:
            ocr_text = ""
            ocr_result = {
                "text": "",
                "confidence": 0.0,
                "low_quality": True,
                "debug": {
                    "engine": settings.resolved_ocr_engine,
                    "boxes": [],
                    "processing_time": 0.0,
                    "error": f"ocr_failed:{exc.__class__.__name__}",
                },
            }
    signals["ocr"] = {
        "enabled": bool(settings.resolved_feature_ocr),
        "text": ocr_text,
        "confidence": float(ocr_result.get("confidence", 0.0) or 0.0),
        "low_quality": bool(ocr_result.get("low_quality", True)),
        "debug": ocr_result.get("debug", {}),
        "text_len": len(ocr_text),
    }
    if ocr_text:
        if _contains_ocr_risk_keywords(ocr_text):
            risk_level = _upgrade_level(risk_level, steps=1)
            evidence.append("OCR 文字包含高風險關鍵字。")
        if not raw_text:
            raw_text = ocr_text

    # CLIP
    clip_result = {"enabled": False, "labels": [], "risk_hint": "low", "reason": "no_image_bytes"}
    if image_bytes:
        try:
            clip_result = analyze_image_semantics(image_bytes)
        except Exception as exc:
            clip_result = {"enabled": False, "labels": [], "risk_hint": "low", "reason": f"clip_failed:{exc.__class__.__name__}"}
    signals["clip"] = clip_result
    if str(clip_result.get("risk_hint", "low")).lower() == "high":
        risk_level = _upgrade_level(risk_level, steps=1)
        evidence.append("圖像語意判定為高風險類型。")

    # TF-IDF variant
    tfidf_result = {
        "enabled": bool(settings.resolved_feature_tfidf_variant),
        "score": 0.0,
        "threshold": settings.resolved_tfidf_threshold,
        "hit": False,
        "matched_example": "",
    }
    if settings.resolved_feature_tfidf_variant:
        try:
            tfidf_result = variant_match_score(raw_text, corpus=_load_variant_corpus())
        except Exception as exc:
            tfidf_result = {
                "enabled": True,
                "score": 0.0,
                "threshold": settings.resolved_tfidf_threshold,
                "hit": False,
                "matched_example": "",
                "error": f"tfidf_failed:{exc.__class__.__name__}",
            }
    signals["tfidf_variant"] = tfidf_result
    if bool(tfidf_result.get("hit", False)):
        risk_level = _upgrade_level(risk_level, steps=1)
        evidence.append("變體比對命中已知詐騙套路。")

    # Context booster
    _booster_input = ocr_text if ocr_text else raw_text
    _level_before_boost = risk_level
    _booster_detection = detect_context_keywords(_booster_input)
    _booster_enabled = settings.resolved_feature_context_booster
    if _booster_enabled and _booster_detection["hit"]:
        risk_level = _upgrade_level(risk_level, steps=1)
        _hit_preview = "、".join(str(h) for h in list(_booster_detection["hits"])[:3])
        evidence.append(f"情境關鍵字命中（{_hit_preview}），風險等級提升。")
    signals["context_booster"] = {
        "enabled": _booster_enabled,
        "hit": _booster_detection["hit"],
        "hits": list(_booster_detection["hits"]),
        "count": int(_booster_detection["count"]),
        "action": "upgrade_level" if (_booster_enabled and _booster_detection["hit"]) else "none",
        "from": _level_before_boost,
        "to": risk_level,
    }

    if classifier_conf >= 0.80 and risk_label in {"scam", "phishing", "investment"}:
        risk_level = "high"
        evidence.append("文字分類器信心高且命中高風險類別。")

    # Weighted confidence
    weighted_components: list[tuple[float, float, str]] = []
    weighted_components.append((0.55, classifier_conf, "classifier"))
    if normalized_url:
        weighted_components.append((0.25, _url_confidence(url_scan_result), "url_scan"))
    if settings.resolved_feature_tfidf_variant:
        weighted_components.append((0.10, _safe_float(tfidf_result.get("score", 0.0)), "tfidf_variant"))
    if image_bytes and bool(clip_result.get("enabled", False)):
        weighted_components.append((0.10, _clip_confidence(clip_result), "clip"))

    weight_total = sum(weight for weight, _, _ in weighted_components) or 1.0
    final_conf = sum(weight * score for weight, score, _ in weighted_components) / weight_total
    final_conf = max(final_conf, _level_confidence(risk_level))
    if url_overall == "malicious":
        final_conf = max(final_conf, 0.90)
    final_conf = max(0.0, min(1.0, final_conf))

    if not evidence:
        evidence.append("尚未命中強烈風險訊號。")

    actions = _ACTION_MAP.get(risk_label, _ACTION_MAP["social"])[:3]
    summary = _summary_sentence(risk_level=risk_level, risk_label=risk_label)

    signals["ensemble"] = {
        "weights": {name: round(weight, 4) for weight, _, name in weighted_components},
        "components": {name: round(score, 4) for _, score, name in weighted_components},
        "risk_level": risk_level,
        "confidence": round(final_conf, 4),
    }

    return {
        "risk_level": risk_level,
        "risk_label": risk_label,
        "confidence": round(final_conf, 4),
        "signals": signals,
        "summary": summary,
        "evidence": evidence[:6],
        "actions": actions,
    }
