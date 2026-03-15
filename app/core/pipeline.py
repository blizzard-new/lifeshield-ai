from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timezone
from hashlib import sha256
from typing import Any
from uuid import uuid4

from app.agents.image_signal_agent import detect_image_signals
from app.agents.memory_store import get_memory_store
from app.agents.profiler import ProfilerAgent
from app.agents.sentinel import run_sentinel
from app.agents.tracker.agent import TrackerAgent
from app.agents.verifier.agent import VerifierAgent
from app.core.fusion_engine import combine as fusion_combine
from app.models.schemas import AnalyzeRequest
from app.services.audit_logger import get_audit_logger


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


class SentinelAgent:
    def analyze(self, payload: AnalyzeRequest) -> dict[str, Any]:
        image_bytes = _decode_image_base64(payload.image_base64)
        text = (payload.text or "").strip()
        url = str(payload.url) if payload.url else None
        source = (payload.source or "text").strip().lower()

        result = run_sentinel(text=text, image_bytes=image_bytes, url=url)
        if not isinstance(result, dict):
            result = {}

        ocr_text = str(result.get("signals", {}).get("ocr", {}).get("text", "")).strip()
        effective_text = text or ocr_text
        image_signal = detect_image_signals(ocr_text if source == "image" else "")
        result.setdefault("signals", {})
        result["signals"]["image_signal_agent"] = image_signal
        result["_pipeline_input"] = {
            "text": text,
            "effective_text": effective_text,
            "ocr_text": ocr_text,
            "url": url or "",
            "source": source,
        }
        return result


class AgentRouter:
    async def run(self, sentinel_result: dict[str, Any]) -> dict[str, Any]:
        data = sentinel_result.get("_pipeline_input", {}) if isinstance(sentinel_result, dict) else {}
        text = str(data.get("effective_text", "")).strip()
        url = str(data.get("url", "")).strip() or None

        profiler = ProfilerAgent()
        verifier = VerifierAgent()
        tracker = TrackerAgent()

        async def _run_profiler() -> dict[str, Any]:
            try:
                output = await asyncio.to_thread(
                    profiler.run_structured,
                    text=text,
                    url=url,
                    sentinel=sentinel_result,
                )
                return output.model_dump() if hasattr(output, "model_dump") else dict(output or {})
            except Exception as exc:
                return {"error": f"{exc.__class__.__name__}: {exc}"}

        async def _run_verifier() -> dict[str, Any]:
            try:
                output = await asyncio.to_thread(verifier.run, text=text)
                return output.model_dump() if hasattr(output, "model_dump") else dict(output or {})
            except Exception as exc:
                return {"error": f"{exc.__class__.__name__}: {exc}"}

        async def _run_tracker() -> dict[str, Any]:
            try:
                output = await asyncio.to_thread(tracker.run, text=text)
                return output.model_dump() if hasattr(output, "model_dump") else dict(output or {})
            except Exception as exc:
                return {"error": f"{exc.__class__.__name__}: {exc}"}

        profiler_data, verifier_data, tracker_data = await asyncio.gather(
            _run_profiler(),
            _run_verifier(),
            _run_tracker(),
        )
        return {
            "profiler": profiler_data,
            "verifier": verifier_data,
            "tracker": tracker_data,
        }


async def analyze_pipeline(payload: AnalyzeRequest) -> dict[str, Any]:
    event_id = str(uuid4())
    sentinel = SentinelAgent()
    agent_router = AgentRouter()

    # 1. call sentinel.analyze(payload)
    sentinel_result = sentinel.analyze(payload)

    # 2. call agent_router.run(sentinel_result)
    router_result = await agent_router.run(sentinel_result)

    # 3. call fusion_engine.combine(sentinel_result, router_result)
    sentinel_public = dict(sentinel_result)
    sentinel_public.pop("_pipeline_input", None)
    result = fusion_combine(
        sentinel_public,
        {
            "profiler": router_result.get("profiler", {}),
            "verifier": router_result.get("verifier", {}),
            "tracker": router_result.get("tracker", {}),
        },
    )

    decision_log: list[dict[str, Any]] = []
    for source_name in ("profiler", "verifier", "tracker"):
        data = router_result.get(source_name, {})
        rows = data.get("decision_log", []) if isinstance(data, dict) else []
        if isinstance(rows, list):
            for row in rows[:30]:
                if isinstance(row, dict):
                    decision_log.append({"agent": source_name, **row})
    decision_log.append(
        {
            "agent": "fusion",
            "step": len(decision_log) + 1,
            "event": "fusion_complete",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "detail": {
                "risk_score": result["risk_score"],
                "risk_level": result["risk_level"],
                "risk_type": result["risk_type"],
            },
        }
    )
    result["decision_log"] = decision_log
    result["agents"] = {
        "sentinel": sentinel_public,
        "profiler": router_result.get("profiler", {}),
        "verifier": router_result.get("verifier", {}),
        "tracker": router_result.get("tracker", {}),
    }

    text_for_memory = (
        str(payload.text or "").strip()
        or str(sentinel_result.get("_pipeline_input", {}).get("effective_text", "")).strip()
    )
    memory_error = ""
    memory_record_id = ""
    # 4. store result to memory
    try:
        if text_for_memory:
            memory_record_id = get_memory_store().add_record(
                text=text_for_memory,
                signals={
                    "classifier": {
                        "label": result["risk_type"],
                        "score": round(float(result["risk_score"]) * 100.0, 2),
                        "matched_keywords": result["signals"][:5],
                    },
                    "sentinel": result["agents"]["sentinel"],
                    "profiler": result["agents"]["profiler"],
                    "verifier": result["agents"]["verifier"],
                    "tracker": result["agents"]["tracker"],
                },
                risk_label=str(result["risk_type"]),
                confidence=float(result["risk_score"]),
                metadata={
                    "source": "core_pipeline",
                    "risk_level": result["risk_level"],
                    "user_id": payload.user_id or "",
                    "session_id": payload.session_id or "",
                },
            )
    except Exception as exc:
        memory_error = f"{exc.__class__.__name__}: {exc}"

    # 5. log audit event
    try:
        audit_text = "\n".join(
            [
                str(payload.text or "").strip(),
                str(payload.url or "").strip() if payload.url else "",
                str(sentinel_result.get("_pipeline_input", {}).get("ocr_text", "")).strip(),
            ]
        ).strip()
        get_audit_logger().log_event(
            {
                "event_id": event_id,
                "stage": "analyze_pipeline",
                "risk_type": result["risk_type"],
                "risk_level": result["risk_level"],
                "risk_score": result["risk_score"],
                "text_hash": sha256((audit_text or "[EMPTY]").encode("utf-8")).hexdigest(),
                "memory_record_id": memory_record_id,
                "memory_error": memory_error,
            }
        )
    except Exception:
        pass

    # 6. return structured response
    result["event_id"] = event_id
    result["memory_record_id"] = memory_record_id
    if memory_error:
        result["memory_error"] = memory_error

    # backward-compatible fields
    result["risk_label"] = str(result["risk_type"])
    result["confidence"] = float(result["risk_score"])
    result["actions"] = list(result["agents"].get("sentinel", {}).get("actions", []))[:3]
    result["embedding_anomaly"] = result["agents"].get("profiler", {}).get("embedding_anomaly")
    result["signals_map"] = {
        "sentinel": result["agents"]["sentinel"].get("signals", {}),
        "profiler": result["agents"]["profiler"].get("signals", {}),
        "verifier": result["agents"]["verifier"].get("verdict", {}),
        "tracker": {"overall_score": result["agents"]["tracker"].get("overall_score", 0.0)},
    }
    return result
