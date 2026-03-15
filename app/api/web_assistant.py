from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter

from app.core.assistant_summary import build_assistant_summary
from app.core.safety_coach import build_safety_coach_reply
from app.core.pipeline import analyze_pipeline
from app.models.schemas import AnalyzeRequest
from app.schemas.web_assistant import (
    AnalyzeImageRequest,
    AnalyzePageRequest,
    AnalyzeTextRequest,
    AnalyzeUrlRequest,
    NormalizedSignal,
    SafetyCoachReply,
    SimilarCase,
    WebAssistantResponse,
)
from app.services.page_analyzer import build_page_analysis_payload, extract_page_signals
from app.services.similar_case_service import retrieve_similar_cases

try:
    from app.services.analyze_flow import analyze_payload
except Exception:  # pragma: no cover
    analyze_payload = None

router = APIRouter(prefix="/api/web-assistant", tags=["web-assistant"])


def _error_response(message: str) -> WebAssistantResponse:
    return WebAssistantResponse(
        ok=False,
        risk_score=0.0,
        risk_level="low",
        risk_type="unknown",
        summary=message,
        reasons=[message],
        raw={"error": message},
    )


def _normalize_risk_type(raw_type: str, risk_score: float, extra_signals: list[dict[str, Any]] | None = None) -> str:
    value = (raw_type or "").strip().lower()
    if value == "investment":
        return "investment"
    if value == "job":
        return "job"
    if value in {"scam", "phishing", "fake_news", "social"}:
        if extra_signals and any("shipping" in str(s.get("label", "")).lower() for s in extra_signals):
            return "shopping"
        return "scam" if risk_score >= 0.2 else "unknown"
    return "unknown"


def _collect_similar_cases(raw: dict[str, Any]) -> list[SimilarCase]:
    out: list[SimilarCase] = []
    seen: set[str] = set()
    candidates: list[dict[str, Any]] = []

    for key in ("matches", "memory_hits"):
        value = raw.get(key, [])
        if isinstance(value, list):
            for row in value:
                if isinstance(row, dict):
                    candidates.append(row)

    signals_map = raw.get("signals_map", {}) if isinstance(raw.get("signals_map"), dict) else {}
    sentinel_map = signals_map.get("sentinel", {}) if isinstance(signals_map.get("sentinel"), dict) else {}
    memory_map = sentinel_map.get("memory", {}) if isinstance(sentinel_map.get("memory"), dict) else {}
    for key in ("matches", "memory_hits"):
        value = memory_map.get(key, [])
        if isinstance(value, list):
            for row in value:
                if isinstance(row, dict):
                    candidates.append(row)

    for row in candidates:
        title = str(row.get("risk_label", "") or row.get("title", "Similar case")).strip() or "Similar case"
        pattern = str(row.get("pattern", "")).strip()
        snippet = str(row.get("key_signals_summary", "") or row.get("summary", "")).strip()
        advice = str(row.get("advice", "")).strip()
        signature = f"{title}|{snippet}"
        if signature in seen:
            continue
        seen.add(signature)
        out.append(
            SimilarCase(
                title=title[:120],
                pattern=pattern[:120],
                snippet=snippet[:240],
                advice=advice[:160],
                source="memory",
            )
        )
        if len(out) >= 5:
            break
    return out


def _build_warning_checklist(
    *,
    risk_type: str,
    reasons: list[str],
    signals: list[NormalizedSignal],
) -> list[str]:
    haystack = " ".join(
        [risk_type.lower(), *[str(item).lower() for item in reasons], *[f"{signal.label} {signal.evidence}".lower() for signal in signals]]
    )
    checks: list[str] = []
    if any(token in haystack for token in ["line", "telegram", "whatsapp", "私訊", "私我", "外部聊天"]):
        checks.append("對方是否要求你離開平台私下溝通？")
    if any(token in haystack for token in ["第三方", "payment link", "paypal", "wise", "外部付款"]):
        checks.append("是否出現第三方付款連結或非平台金流？")
    if any(token in haystack for token in ["otp", "驗證碼", "cvv", "卡號", "銀行帳號", "個資"]):
        checks.append("是否被要求提供 OTP、卡號、銀行帳號或個資？")
    if any(token in haystack for token in ["form", "表單", "forms.gle", "typeform"]):
        checks.append("是否要求填寫外部表單或陌生驗證頁？")
    if any(token in haystack for token in ["driver", "courier", "司機", "物流代取"]):
        checks.append("是否以司機代取貨或異常物流流程施壓？")
    if not checks:
        checks = [
            "確認網址與客服是否為官方來源。",
            "不提供付款與個資，先完成平台內查證。",
            "保留證據，必要時向平台或 165 反詐騙通報。",
        ]
    return checks[:5]


def _collect_signals(raw: dict[str, Any], extra_signals: list[dict[str, Any]] | None = None) -> list[NormalizedSignal]:
    signals: list[NormalizedSignal] = []

    signal_items = raw.get("signals", [])
    if isinstance(signal_items, list):
        for item in signal_items:
            text = str(item)
            if text.startswith("url"):
                signals.append(NormalizedSignal(type="url", label="URL risk", score=0.7, evidence=text))
            elif text.startswith("verifier"):
                signals.append(NormalizedSignal(type="factcheck", label="Fact-check signal", score=0.7, evidence=text))
            elif text.startswith("sentinel"):
                signals.append(NormalizedSignal(type="pattern", label="Sentinel signal", score=0.6, evidence=text))

    agents = raw.get("agents", {}) if isinstance(raw.get("agents"), dict) else {}
    sentinel = agents.get("sentinel", {}) if isinstance(agents.get("sentinel"), dict) else {}
    sentinel_signals = sentinel.get("signals", {}) if isinstance(sentinel.get("signals"), dict) else {}
    classifier = sentinel_signals.get("classifier", {}) if isinstance(sentinel_signals.get("classifier"), dict) else {}
    for kw in classifier.get("matched_keywords", []) if isinstance(classifier.get("matched_keywords"), list) else []:
        signals.append(
            NormalizedSignal(
                type="keyword",
                label="Keyword match",
                score=0.7,
                evidence=str(kw),
            )
        )

    ocr = sentinel_signals.get("ocr", {}) if isinstance(sentinel_signals.get("ocr"), dict) else {}
    ocr_text = str(ocr.get("text", "")).strip()
    if ocr_text:
        signals.append(
            NormalizedSignal(
                type="ocr",
                label="OCR text detected",
                score=0.6,
                evidence=ocr_text[:220],
            )
        )

    if extra_signals:
        for row in extra_signals:
            try:
                signals.append(NormalizedSignal(**row))
            except Exception:
                continue

    dedup: list[NormalizedSignal] = []
    seen: set[str] = set()
    for row in signals:
        key = f"{row.type}|{row.label}|{row.evidence}"
        if key in seen:
            continue
        seen.add(key)
        dedup.append(row)
    return dedup[:20]


async def _run_pipeline(payload: AnalyzeRequest) -> dict[str, Any]:
    if callable(analyze_pipeline):
        return await analyze_pipeline(payload)
    if callable(analyze_payload):
        result = await asyncio.to_thread(analyze_payload, payload)
        if hasattr(result, "model_dump"):
            return result.model_dump()
        return dict(result)
    raise RuntimeError("No analysis pipeline available")


def _normalize_response(raw: dict[str, Any], extra_signals: list[dict[str, Any]] | None = None) -> WebAssistantResponse:
    risk_score = float(raw.get("risk_score", raw.get("confidence", 0.0)) or 0.0)
    risk_level = str(raw.get("risk_level", "low")).lower()
    raw_type = str(raw.get("risk_type", raw.get("risk_label", "unknown"))).lower()
    signals = _collect_signals(raw, extra_signals=extra_signals)

    explanation = raw.get("explanation", {}) if isinstance(raw.get("explanation"), dict) else {}
    reasons = explanation.get("reason", []) if isinstance(explanation.get("reason"), list) else []
    if not reasons:
        reasons = [str(item) for item in (raw.get("evidence", []) if isinstance(raw.get("evidence"), list) else [])]

    normalized_reasons = [str(r) for r in reasons][:6]
    suggestions = [str(item) for item in (raw.get("actions", []) if isinstance(raw.get("actions"), list) else [])][:5]
    normalized_type = _normalize_risk_type(raw_type, risk_score, extra_signals=extra_signals)
    query_text = " ".join(
        [
            str(explanation.get("summary", "") or ""),
            *normalized_reasons,
            *suggestions,
            *[f"{signal.label} {signal.evidence}" for signal in signals],
        ]
    ).strip()
    retrieved_similar_rows = retrieve_similar_cases(query_text, risk_type=normalized_type, top_k=3)
    similar_cases: list[SimilarCase] = []
    seen_cases: set[str] = set()
    for row in retrieved_similar_rows:
        try:
            case = SimilarCase(
                title=str(row.get("title", "Similar case")).strip()[:120] or "Similar case",
                pattern=str(row.get("pattern", "")).strip()[:120],
                snippet=str(row.get("snippet", "")).strip()[:240],
                advice=str(row.get("advice", "")).strip()[:160],
                source="memory" if str(row.get("source", "")).strip().lower() == "memory" else "retrieval",
            )
        except Exception:
            continue
        signature = f"{case.title}|{case.snippet}"
        if signature in seen_cases:
            continue
        seen_cases.add(signature)
        similar_cases.append(case)
        if len(similar_cases) >= 3:
            break

    if len(similar_cases) < 3:
        for case in _collect_similar_cases(raw):
            signature = f"{case.title}|{case.snippet}"
            if signature in seen_cases:
                continue
            seen_cases.add(signature)
            similar_cases.append(case)
            if len(similar_cases) >= 3:
                break

    summary = build_assistant_summary(
        {
            "risk_level": risk_level,
            "risk_type": normalized_type,
            "summary": str(explanation.get("summary", "") or ""),
            "reasons": normalized_reasons,
            "suggestions": suggestions,
            "signals": [signal.model_dump() for signal in signals],
        }
    )
    safety_coach_payload = build_safety_coach_reply(
        {
            "risk_level": risk_level,
            "risk_type": normalized_type,
            "summary": summary,
            "reasons": normalized_reasons,
            "suggestions": suggestions,
            "signals": [signal.model_dump() for signal in signals],
        }
    )
    safety_coach = SafetyCoachReply(
        safe_reply_examples=[
            str(item).strip() for item in (safety_coach_payload.get("safe_reply_examples", []) if isinstance(safety_coach_payload, dict) else []) if str(item).strip()
        ][:3],
        next_actions=[
            str(item).strip() for item in (safety_coach_payload.get("next_actions", []) if isinstance(safety_coach_payload, dict) else []) if str(item).strip()
        ][:3],
    )
    warning_checklist = _build_warning_checklist(
        risk_type=normalized_type,
        reasons=normalized_reasons,
        signals=signals,
    )
    return WebAssistantResponse(
        ok=True,
        risk_score=max(0.0, min(1.0, risk_score)),
        risk_level="high" if risk_level == "high" else "medium" if risk_level == "medium" else "low",
        risk_type=normalized_type,  # type: ignore[arg-type]
        summary=summary,
        signals=signals,
        reasons=normalized_reasons,
        suggestions=suggestions,
        similar_cases=similar_cases,
        safety_coach=safety_coach,
        warning_checklist=warning_checklist,
        raw=raw,
    )


@router.post("/analyze-text", response_model=WebAssistantResponse)
async def analyze_text(payload: AnalyzeTextRequest) -> WebAssistantResponse:
    try:
        raw = await _run_pipeline(AnalyzeRequest(text=payload.text.strip(), source="text"))
        return _normalize_response(raw)
    except Exception as exc:
        return _error_response(f"analyze-text failed: {exc.__class__.__name__}")


@router.post("/analyze-url", response_model=WebAssistantResponse)
async def analyze_url(payload: AnalyzeUrlRequest) -> WebAssistantResponse:
    try:
        url = str(payload.url)
        text = f"Analyze URL risk: {url}"
        raw = await _run_pipeline(AnalyzeRequest(text=text, url=url, source="text"))
        return _normalize_response(raw)
    except Exception as exc:
        return _error_response(f"analyze-url failed: {exc.__class__.__name__}")


@router.post("/analyze-page", response_model=WebAssistantResponse)
async def analyze_page(payload: AnalyzePageRequest) -> WebAssistantResponse:
    try:
        page_payload = build_page_analysis_payload(
            url=str(payload.url),
            title=payload.title,
            selected_text=payload.selected_text,
            visible_text=payload.visible_text,
            meta={**payload.meta.model_dump(), **payload.meta.extra},
        )
        page_signals = extract_page_signals(
            url=str(payload.url),
            title=payload.title,
            selected_text=payload.selected_text,
            visible_text=payload.visible_text,
            meta={**payload.meta.model_dump(), **payload.meta.extra},
        )
        raw = await _run_pipeline(AnalyzeRequest(**page_payload))
        return _normalize_response(raw, extra_signals=page_signals)
    except Exception as exc:
        return _error_response(f"analyze-page failed: {exc.__class__.__name__}")


@router.post("/analyze-image", response_model=WebAssistantResponse)
async def analyze_image(payload: AnalyzeImageRequest) -> WebAssistantResponse:
    try:
        raw = await _run_pipeline(
            AnalyzeRequest(
                text="",
                source="image",
                image_base64=payload.image_base64,
            )
        )
        return _normalize_response(raw)
    except Exception as exc:
        return _error_response(f"analyze-image failed: {exc.__class__.__name__}")
