from __future__ import annotations

import base64
from typing import Any
from uuid import uuid4

from app.agents.memory_store import get_memory_store
from app.agents.profiler import ProfilerAgent
from app.agents.sentinel import run_sentinel
from app.core.config import get_settings
from app.ml.anomaly_detector import get_embedding_anomaly_detector
from app.models.schemas import AnalyzeRequest, AnalyzeResult


def _decode_image_base64(image_base64: str | None) -> bytes | None:
    value = (image_base64 or "").strip()
    if not value:
        return None
    if "," in value and value.lower().startswith("data:image/"):
        value = value.split(",", 1)[1]
    try:
        return base64.b64decode(value, validate=True)
    except Exception:
        return None


def _embedding_fallback_payload(notes: str, model_id: str = "") -> dict[str, Any]:
    return {
        "available": False,
        "predicted_cluster": "unknown",
        "anomaly_score": 0.0,
        "similarities": {"normal": 0.0, "scam": 0.0},
        "model_id": model_id,
        "notes": notes,
    }


def analyze_payload(payload: AnalyzeRequest) -> AnalyzeResult:
    settings = get_settings()
    image_bytes = _decode_image_base64(payload.image_base64)
    sentinel = run_sentinel(
        text=payload.text,
        image_bytes=image_bytes,
        url=str(payload.url) if payload.url else None,
    )

    profiler_output = None
    try:
        profiler_output = ProfilerAgent().run_structured(
            text=payload.text,
            url=str(payload.url) if payload.url else None,
            user_id=payload.user_id,
            session_id=payload.session_id,
            context=payload.context,
            sentinel=sentinel,
        )
    except Exception:
        profiler_output = None

    risk_label = sentinel.get("risk_label", "social")
    confidence = float(sentinel.get("confidence", 0.0))
    risk_level = sentinel.get("risk_level", "low")
    evidence = list(sentinel.get("evidence", []))[:6]
    actions = list(sentinel.get("actions", []))[:3]
    signals = dict(sentinel.get("signals", {}))
    embedding_anomaly: dict[str, Any] | None = None

    if profiler_output is not None:
        profiler_payload = profiler_output.model_dump()
        signals["profiler"] = profiler_payload
        profiler_embedding = profiler_payload.get("embedding_anomaly")
        if isinstance(profiler_embedding, dict):
            embedding_anomaly = profiler_embedding
        prof_score = float(profiler_output.risk_score) / 100.0
        confidence = max(confidence, prof_score)
        if profiler_output.risk_label == "scam":
            risk_label = "scam"
            risk_level = "high"
        elif profiler_output.risk_label == "suspicious" and risk_level == "low":
            risk_level = "medium"

        for reason in profiler_output.reasons:
            reason_value = str(reason).strip()
            if reason_value and reason_value not in evidence:
                evidence.append(reason_value)
            if len(evidence) >= 6:
                break

        for action in profiler_output.recommended_actions:
            action_value = str(action).strip()
            if action_value and action_value not in actions:
                actions.append(action_value)
            if len(actions) >= 3:
                break

    if embedding_anomaly is None:
        try:
            detector = get_embedding_anomaly_detector()
            embedding_anomaly = detector.detect(payload.text)
        except Exception as exc:
            embedding_anomaly = _embedding_fallback_payload(
                notes=f"{exc.__class__.__name__}: {exc}",
                model_id="",
            )

    signals["embedding_anomaly"] = (
        embedding_anomaly
        if isinstance(embedding_anomaly, dict)
        else _embedding_fallback_payload(notes="embedding_anomaly_missing")
    )

    memory_signal: dict[str, object] = {
        "enabled": bool(settings.resolved_feature_memory),
        "hit": False,
        "similarity": 0.0,
        "threshold": float(settings.resolved_memory_sim_threshold),
        "matches": [],
        "memory_hits": [],
        "summary": "",
    }
    if settings.resolved_feature_memory:
        try:
            filters: dict[str, object] = {}
            if payload.user_id:
                filters["user_id"] = payload.user_id
            if payload.session_id:
                filters["session_id"] = payload.session_id
            entities = payload.context.get("entities") if isinstance(payload.context, dict) else None
            if isinstance(entities, dict) and entities:
                filters["entities"] = entities

            memory_result = get_memory_store().query(
                payload.text,
                top_k=settings.resolved_memory_top_k,
                filters=filters or None,
            )
            memory_signal = {
                "enabled": bool(memory_result.get("enabled", True)),
                "backend": str(memory_result.get("backend", "keyword")),
                "hit": bool(memory_result.get("hit", False)),
                "similarity": float(memory_result.get("similarity", 0.0) or 0.0),
                "threshold": float(memory_result.get("threshold", settings.resolved_memory_sim_threshold)),
                "matches": memory_result.get("matches", []),
                "memory_hits": memory_result.get("memory_hits", []),
                "summary": str(memory_result.get("summary", "")),
            }
            if memory_signal["hit"]:
                confidence = max(confidence, float(memory_signal["similarity"]) * 0.92)
                summary = str(memory_signal.get("summary", "")).strip()
                if summary and summary not in evidence:
                    evidence.append(summary)
        except Exception as exc:
            memory_signal = {
                "enabled": True,
                "hit": False,
                "similarity": 0.0,
                "threshold": float(settings.resolved_memory_sim_threshold),
                "matches": [],
                "memory_hits": [],
                "summary": "Memory query failed; fallback result returned.",
                "error": f"{exc.__class__.__name__}: {exc}",
            }
    signals["memory"] = memory_signal

    return AnalyzeResult(
        event_id=str(uuid4()),
        risk_label=risk_label,
        confidence=confidence,
        risk_level=risk_level,
        evidence=evidence[:6],
        actions=actions[:3],
        signals=signals,
        embedding_anomaly=embedding_anomaly,
    )
