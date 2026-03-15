from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import importlib
from time import perf_counter
from typing import Any, Literal, cast
from uuid import uuid4

from app.agents.company_registry import lookup_company
from app.agents.domain_intel import analyze_domain_intel
from app.agents.fact_check import fact_check
from app.agents.image_signal import extract_image_signals
from app.agents.ner import extract_entities
from app.agents.url_heuristic import analyze_url_signals
from app.agents.url_scan import scan_url
from app.agents.wiki_lookup import lookup_wikipedia
from app.core.config import get_settings
from app.models.schemas import AnalyzeRequest, RiskType
from app.services.agent_base import AgentContext, AgentResult, BaseAgent
from app.services.agent_registry import AgentRegistry
from app.services.audit_logger import get_audit_logger
from app.services.calibration import ConfidenceCalibrator
from app.services.classifier import RiskClassifier
from app.utils.pii_redact import redact_pii

RouteRiskLevel = Literal["low", "medium", "high"]

_ACTION_MAP: dict[RiskType, list[str]] = {
    "fake_news": [
        "Do not forward this message before verification.",
        "Cross-check with at least two trusted sources.",
        "Verify the original source and publication date.",
    ],
    "scam": [
        "Stop contact and do not transfer funds.",
        "Keep screenshots and transaction evidence.",
        "Report to the platform and anti-fraud hotline (165).",
    ],
    "phishing": [
        "Do not click links or submit credentials.",
        "Reset passwords from official channels immediately.",
        "Enable MFA and monitor account login history.",
    ],
    "job": [
        "Reject upfront-fee or deposit requests.",
        "Verify recruiter identity through official channels.",
        "Do not share personal documents before verification.",
    ],
    "investment": [
        "Avoid private-wallet or personal-account transfers.",
        "Validate license and historical records first.",
        "Treat guaranteed-profit claims as high risk.",
    ],
    "social": [
        "Verify sender identity via a second channel.",
        "Delay response until request authenticity is confirmed.",
        "Do not share OTP, password, or payment details.",
    ],
}

_EVIDENCE_PRIORITY: dict[str, int] = {
    "classifier_base": 0,
    "classifier_keywords": 5,
    "safe_browsing": 10,
    "memory": 15,
    "pattern_engine": 18,
    "image_signal": 20,
    "fact_check": 25,
    "domain_intel": 30,
    "url_heuristic": 35,
    "company_registry": 45,
    "wiki_lookup": 50,
    "ner": 55,
    "mcp_aggregator": 60,
}


@dataclass
class AgentRouteResult:
    event_id: str
    risk_label: RiskType
    confidence: float
    risk_level: RouteRiskLevel
    evidence: list[str]
    actions: list[str]
    signals: dict[str, Any]


def _primary_url(context: AgentContext) -> str | None:
    urls = context.get("urls", [])
    if not urls:
        return None
    value = str(urls[0]).strip()
    return value or None


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _input_type(source: str, has_url: bool) -> str:
    normalized = (source or "").strip().lower()
    if normalized == "image":
        return "image"
    if has_url:
        return "url"
    return "text"


def _build_key_signals_summary(signals: dict[str, Any]) -> str:
    heuristic = signals.get("url_heuristic", {}) if isinstance(signals.get("url_heuristic"), dict) else {}
    safe = signals.get("safe_browsing", {}) if isinstance(signals.get("safe_browsing"), dict) else {}
    fact = signals.get("fact_check", {}) if isinstance(signals.get("fact_check"), dict) else {}
    memory = signals.get("memory", {}) if isinstance(signals.get("memory"), dict) else {}
    pattern = signals.get("pattern_engine", {}) if isinstance(signals.get("pattern_engine"), dict) else {}
    image = signals.get("image_signal", {}) if isinstance(signals.get("image_signal"), dict) else {}

    pat_boost = _safe_float(pattern.get("pattern_boost", 0.0))
    return (
        f"url_suspect={int(bool(heuristic.get('suspect', False)))}, "
        f"sb_hit={int(bool(safe.get('is_malicious', False)))}, "
        f"fc_hit={int(bool(fact.get('has_related_claim', False)))}, "
        f"mem_hit={int(bool(memory.get('hit', False)))}, "
        f"pat_boost={pat_boost:.2f}, "
        f"img_hit={int(bool(image.get('hit', False)))}"
    )


def _unique_keep_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    output: list[str] = []
    for item in items:
        value = (item or "").strip()
        if not value or value in seen:
            continue
        seen.add(value)
        output.append(value)
    return output


def _finalize_evidence(
    evidence: list[str],
    risk_label: RiskType,
    confidence: float,
    max_items: int,
) -> list[str]:
    output = _unique_keep_order(evidence)
    fallback = [
        f"Classifier: predicted `{risk_label}` risk ({int(round(confidence * 100))}/100).",
        "No single signal is conclusive; verify through official channels.",
    ]
    min_keep = min(2, max(1, max_items))
    for line in fallback:
        if len(output) >= min_keep:
            break
        if line not in output:
            output.append(line)
    return output[:max(1, max_items)]


def _risk_level_by_rules(risk_label: RiskType, confidence: float, signals: dict[str, Any]) -> RouteRiskLevel:
    score = int(round(max(0.0, min(1.0, confidence)) * 100))
    safe = signals.get("safe_browsing", {})
    heuristic = signals.get("url_heuristic", {})
    image_signal = signals.get("image_signal", {})

    url_malicious = bool(safe.get("is_malicious", False))
    heuristic_suspect = bool(heuristic.get("suspect", False))
    image_hit = bool(image_signal.get("hit", False))

    if url_malicious:
        return "high"
    if risk_label in {"scam", "phishing", "investment"}:
        if score >= 60 or heuristic_suspect or image_hit:
            return "high"
        if score >= 35:
            return "medium"
        return "low"
    if score >= 75:
        return "high"
    if score >= 45:
        return "medium"
    return "low"


def _candidate_entities_for_wiki(entities: dict[str, list[str]]) -> list[str]:
    output: list[str] = []
    for key in ("company_like", "person_like"):
        for item in entities.get(key, []):
            value = (item or "").strip()
            if value and value not in output:
                output.append(value)
            if len(output) >= 2:
                return output
    return output


class URLHeuristicAgent(BaseAgent):
    def __init__(self) -> None:
        super().__init__(name="url_heuristic", feature_flag="resolved_feature_url_heuristic", order=10)

    def run(self, payload: AnalyzeRequest, context: AgentContext) -> AgentResult:
        text = context.get("text", "")
        url = _primary_url(context)
        heuristic_input = "\n".join([part for part in [text, url or ""] if part])
        result = analyze_url_signals(heuristic_input)
        result["enabled"] = True
        evidence = ""
        if result.get("url_count", 0) > 0:
            evidence = str(result.get("summary", "")).strip()
        return {"enabled": True, "ok": True, "evidence_text": evidence, "data": result}


class SafeBrowsingAgent(BaseAgent):
    def __init__(self) -> None:
        super().__init__(name="safe_browsing", feature_flag="resolved_feature_url_scan", order=20)

    def run(self, payload: AnalyzeRequest, context: AgentContext) -> AgentResult:
        url = _primary_url(context)
        if not url:
            data = {
                "enabled": True,
                "is_malicious": False,
                "threat_types": [],
                "matched_url": "",
                "status": "skipped",
                "evidence_text": "Safe Browsing: skipped (no URL provided).",
            }
            return {"enabled": True, "ok": True, "evidence_text": "", "data": data}

        result = scan_url(url)
        if not isinstance(result, dict):
            result = {}
        result["enabled"] = True
        evidence = str(result.get("evidence_text", "")).strip()
        return {"enabled": True, "ok": True, "evidence_text": evidence, "data": result}


class ImageSignalAgent(BaseAgent):
    def __init__(self) -> None:
        super().__init__(name="image_signal", feature_flag="resolved_feature_image_signal", order=30)

    def run(self, payload: AnalyzeRequest, context: AgentContext) -> AgentResult:
        source = str(context.get("source", "text")).lower()
        text = context.get("text", "")
        if source != "image":
            return {"enabled": True, "ok": True, "evidence_text": "", "data": {"enabled": True, "hit": False}}

        result = extract_image_signals(text)
        if not isinstance(result, dict):
            result = {}
        result["enabled"] = True
        evidence = str(result.get("evidence_text", "")).strip() if bool(result.get("hit", False)) else ""
        return {"enabled": True, "ok": True, "evidence_text": evidence, "data": result}


class FactCheckAgent(BaseAgent):
    def __init__(self) -> None:
        super().__init__(name="fact_check", feature_flag="resolved_feature_fact_check", order=40)

    def run(self, payload: AnalyzeRequest, context: AgentContext) -> AgentResult:
        text = context.get("text", "")
        result = fact_check(text)
        if not isinstance(result, dict):
            result = {}
        data = {
            "enabled": True,
            "has_related_claim": bool(result.get("has_related_claim", False)),
            "best_score": _safe_float(result.get("best_score", 0.0)),
            "reference_links": result.get("reference_links", []),
        }
        evidence = ""
        if data["has_related_claim"]:
            evidence = str(result.get("evidence_text", "")).strip()
        return {"enabled": True, "ok": True, "evidence_text": evidence, "data": data}


class NerAgent(BaseAgent):
    def __init__(self) -> None:
        super().__init__(name="ner", feature_flag="resolved_feature_ner", order=50)

    def run(self, payload: AnalyzeRequest, context: AgentContext) -> AgentResult:
        text = context.get("text", "")
        url = _primary_url(context)
        entity_result = extract_entities("\n".join([part for part in [text, url or ""] if part]))
        if not isinstance(entity_result, dict):
            entity_result = {}
        entities = entity_result.get("entities", {})
        if not isinstance(entities, dict):
            entities = {}
        context["entities"] = cast(dict[str, list[str]], entities)
        summary = str(entity_result.get("evidence_text", "")).strip()
        has_entities = any(isinstance(v, list) and v for v in entities.values())
        data = {
            "enabled": True,
            "entities": entities,
            "summary": summary,
        }
        return {"enabled": True, "ok": True, "evidence_text": summary if has_entities else "", "data": data}


class WikiLookupAgent(BaseAgent):
    def __init__(self) -> None:
        super().__init__(name="wiki_lookup", feature_flag="resolved_feature_wiki_lookup", order=60)

    def run(self, payload: AnalyzeRequest, context: AgentContext) -> AgentResult:
        entities = context.get("entities", {})
        wiki_queries: list[dict[str, Any]] = []
        for candidate in _candidate_entities_for_wiki(entities):
            info = lookup_wikipedia(candidate, lang="zh")
            if not isinstance(info, dict):
                info = {}
            info["query"] = candidate
            wiki_queries.append(info)
            if len(wiki_queries) >= 2:
                break
        hit = next((row for row in wiki_queries if bool(row.get("found", False))), None)
        evidence = str(hit.get("evidence_text", "")).strip() if hit else ""
        return {"enabled": True, "ok": True, "evidence_text": evidence, "data": {"enabled": True, "queries": wiki_queries}}


class CompanyRegistryAgent(BaseAgent):
    def __init__(self) -> None:
        super().__init__(name="company_registry", feature_flag="resolved_feature_company_registry", order=70)

    def run(self, payload: AnalyzeRequest, context: AgentContext) -> AgentResult:
        entities = context.get("entities", {})
        company_items = entities.get("company_like", []) if isinstance(entities, dict) else []
        if company_items:
            result = lookup_company(company_items[0])
            if not isinstance(result, dict):
                result = {}
        else:
            result = {
                "registered": False,
                "company_name": "",
                "info": "",
                "evidence_text": "",
            }
        result["enabled"] = True
        evidence = ""
        if bool(result.get("registered", False)):
            evidence = str(result.get("evidence_text", "")).strip()
        return {"enabled": True, "ok": True, "evidence_text": evidence, "data": result}


class DomainIntelAgent(BaseAgent):
    def __init__(self) -> None:
        super().__init__(name="domain_intel", feature_flag="resolved_feature_domain_intel", order=80)

    def run(self, payload: AnalyzeRequest, context: AgentContext) -> AgentResult:
        text = context.get("text", "")
        url = _primary_url(context)
        result = analyze_domain_intel(text, url=url)
        if not isinstance(result, dict):
            result = {}
        result["enabled"] = True
        evidence = ""
        if bool(result.get("suspect", False)):
            evidence = str(result.get("evidence_text", "")).strip()
        return {"enabled": True, "ok": True, "evidence_text": evidence, "data": result}


class MemoryAgent(BaseAgent):
    def __init__(self) -> None:
        super().__init__(name="memory", feature_flag="resolved_feature_memory", order=90)

    def run(self, payload: AnalyzeRequest, context: AgentContext) -> AgentResult:
        settings = context.get("config")
        text = context.get("text", "")
        entities = context.get("entities", {}) if isinstance(context.get("entities"), dict) else {}

        from app.agents.memory_store import get_memory_store

        memory_store = get_memory_store()
        context["memory_store"] = memory_store
        filters: dict[str, Any] = {}
        if payload.user_id:
            filters["user_id"] = payload.user_id
        if payload.session_id:
            filters["session_id"] = payload.session_id
        if entities:
            filters["entities"] = entities
        memory_result = memory_store.query(
            text,
            top_k=max(1, int(getattr(settings, "resolved_memory_top_k", 3) or 3)),
            filters=filters or None,
        )

        hit = bool(memory_result.get("hit", False))
        similarity = _safe_float(memory_result.get("similarity", 0.0))
        top_match = memory_result.get("top_match") if isinstance(memory_result.get("top_match"), dict) else {}
        matches = memory_result.get("matches") if isinstance(memory_result.get("matches"), list) else []
        summary = str(memory_result.get("summary", "")).strip()

        weight = _safe_float(getattr(settings, "resolved_w_memory", 0.0))
        risk_boost = min(1.0, weight * max(0.0, similarity)) if hit else 0.0
        threshold = _safe_float(getattr(settings, "resolved_memory_sim_threshold", 0.8), 0.8)
        data = {
            "enabled": True,
            "backend": str(memory_result.get("backend", "keyword")),
            "hit": hit,
            "similarity": round(similarity, 4),
            "top_match_id": str(top_match.get("record_id", "")) if top_match else "",
            "top_match_label": str(top_match.get("risk_label", "")) if top_match else "",
            "risk_boost": round(risk_boost, 4),
            "threshold": round(threshold, 4),
            "matches": matches[: max(1, int(getattr(settings, "resolved_memory_top_k", 3) or 3))],
            "memory_hits": matches[: max(1, int(getattr(settings, "resolved_memory_top_k", 3) or 3))],
            "summary": summary,
        }
        evidence = ""
        if hit:
            evidence = summary or f"Memory: similar to known scam variant (sim={similarity:.2f}) - treat as high risk."
        return {"enabled": True, "ok": True, "evidence_text": evidence, "data": data}


class PatternEngineAgent(BaseAgent):
    def __init__(self) -> None:
        super().__init__(name="pattern_engine", feature_flag="resolved_feature_pattern_engine", order=100)

    def run(self, payload: AnalyzeRequest, context: AgentContext) -> AgentResult:
        module = importlib.import_module("app.agents.pattern_engine")
        fn = getattr(module, "analyze_patterns", None) or getattr(module, "analyze_pattern", None)
        if not callable(fn):
            return {"enabled": False, "ok": True, "evidence_text": "", "data": {"enabled": False, "pattern_boost": 0.0}}
        text = context.get("text", "")
        result = fn(text)  # type: ignore[misc]
        if not isinstance(result, dict):
            result = {}
        result["enabled"] = True
        evidence = str(result.get("evidence_text", "")).strip()
        return {"enabled": True, "ok": True, "evidence_text": evidence, "data": result}


class MCPAggregatorAgent(BaseAgent):
    def __init__(self) -> None:
        super().__init__(name="mcp_aggregator", feature_flag="resolved_feature_mcp_aggregator", order=110)

    def run(self, payload: AnalyzeRequest, context: AgentContext) -> AgentResult:
        module = importlib.import_module("app.services.mcp_aggregator")
        fn = getattr(module, "aggregate", None)
        if not callable(fn):
            return {"enabled": False, "ok": True, "evidence_text": "", "data": {"enabled": False, "components": []}}
        result = fn(context.get("signals", {}))  # type: ignore[misc]
        if not isinstance(result, dict):
            result = {}
        result["enabled"] = True
        evidence = str(result.get("evidence_text", "")).strip()
        return {"enabled": True, "ok": True, "evidence_text": evidence, "data": result}


class AgentRouter:
    def __init__(self) -> None:
        self.classifier = RiskClassifier()
        self.registry = AgentRegistry()
        self._register_default_agents()

    def _register_default_agents(self) -> None:
        self.registry.register(URLHeuristicAgent())
        self.registry.register(SafeBrowsingAgent())
        self.registry.register(ImageSignalAgent())
        self.registry.register(FactCheckAgent())
        self.registry.register(NerAgent())
        self.registry.register(WikiLookupAgent())
        self.registry.register(CompanyRegistryAgent())
        self.registry.register(DomainIntelAgent())
        self.registry.register(MemoryAgent())
        self.registry.register(PatternEngineAgent())
        self.registry.register(MCPAggregatorAgent())

    def route(self, payload: AnalyzeRequest) -> AgentRouteResult:
        event_id = str(uuid4())
        started = perf_counter()
        errors: list[str] = []

        settings = get_settings()
        text = (payload.text or "").strip()
        url = str(payload.url).strip() if payload.url else None
        source = (getattr(payload, "source", "text") or "text").strip().lower()

        classifier_result = self.classifier.classify(text, url=url)
        risk_label: RiskType = classifier_result.risk_type
        confidence = max(0.0, min(1.0, classifier_result.risk_score / 100.0))

        signals: dict[str, Any] = {
            "classifier": {
                "label": risk_label,
                "confidence": round(confidence, 4),
                "score": int(round(confidence * 100)),
                "matched_keywords": classifier_result.matched_keywords[:8],
            }
        }

        evidence_candidates: list[tuple[int, str]] = []
        evidence_candidates.append(
            (
                _EVIDENCE_PRIORITY["classifier_base"],
                f"Classifier: predicted `{risk_label}` risk ({int(round(confidence * 100))}/100).",
            )
        )
        if classifier_result.matched_keywords:
            evidence_candidates.append(
                (
                    _EVIDENCE_PRIORITY["classifier_keywords"],
                    "Classifier keywords: " + ", ".join(classifier_result.matched_keywords[:5]),
                )
            )

        context: AgentContext = {
            "text": text,
            "ocr_text": text if source == "image" else "",
            "urls": [url] if url else [],
            "entities": {},
            "signals": signals,
            "config": settings,
            "source": source,
        }

        agent_results = self.registry.run_all(payload, context)
        for name, result in agent_results.items():
            if not bool(result.get("ok", True)):
                errors.append(f"{name}_failed")
            data = result.get("data", {})
            if not isinstance(data, dict):
                data = {}
            data.setdefault("enabled", bool(result.get("enabled", False)))
            if not bool(result.get("ok", True)) and "error" not in data:
                data["error"] = f"{name}_failed"
            signals[name] = data

            evidence_text = str(result.get("evidence_text", "")).strip()
            if evidence_text:
                priority = _EVIDENCE_PRIORITY.get(name, 90)
                evidence_candidates.append((priority, evidence_text))

        safe_signal = signals.get("safe_browsing", {})
        if isinstance(safe_signal, dict) and bool(safe_signal.get("is_malicious", False)):
            confidence = max(confidence, 0.93)
            if risk_label in {"fake_news", "social"}:
                risk_label = "phishing"

        memory_signal = signals.get("memory", {})
        if isinstance(memory_signal, dict) and bool(memory_signal.get("enabled", False)):
            risk_boost = _safe_float(memory_signal.get("risk_boost", 0.0))
            if risk_boost > 0.0:
                confidence = max(0.0, min(1.0, confidence + risk_boost))

        raw_confidence = max(0.0, min(1.0, confidence))
        calibrated_confidence = raw_confidence
        calibration_error = ""
        calibration_enabled = settings.resolved_feature_calibration
        if calibration_enabled:
            try:
                calibrator = ConfidenceCalibrator(
                    mode=settings.resolved_calibration_mode,
                    temperature=settings.resolved_calibration_temperature,
                )
                calibrated_confidence = max(0.0, min(1.0, calibrator.calibrate(raw_confidence)))
            except Exception:
                calibrated_confidence = raw_confidence
                calibration_error = "calibration_failed"

        confidence = calibrated_confidence
        signals["confidence_raw"] = round(raw_confidence, 4)
        signals["confidence_calibrated"] = round(calibrated_confidence, 4)
        signals["calibration"] = {
            "enabled": calibration_enabled,
            "mode": settings.resolved_calibration_mode,
            "temperature": round(settings.resolved_calibration_temperature, 4),
            "confidence_raw": round(raw_confidence, 4),
            "confidence_calibrated": round(calibrated_confidence, 4),
            "delta": round(calibrated_confidence - raw_confidence, 4),
        }
        if calibration_error:
            signals["calibration"]["error"] = calibration_error
            errors.append(calibration_error)

        signals["classifier"]["label"] = risk_label
        signals["classifier"]["confidence"] = round(confidence, 4)
        signals["classifier"]["score"] = int(round(confidence * 100))

        risk_level = _risk_level_by_rules(risk_label, confidence, signals=signals)

        if isinstance(memory_signal, dict) and bool(memory_signal.get("enabled", False)):
            if settings.resolved_feature_memory_autosave:
                try:
                    should_save = bool(text) and risk_level == "high" and confidence >= 0.80
                    if should_save:
                        memory_store = context.get("memory_store")
                        if memory_store is None:
                            from app.agents.memory_store import get_memory_store

                            memory_store = get_memory_store()
                        saved_id = memory_store.add_record(
                            text=text,
                            signals=signals,
                            risk_label=risk_label,
                            confidence=confidence,
                            metadata={
                                "source": source,
                                "url": url or "",
                                "risk_level": risk_level,
                                "confidence": round(confidence, 4),
                                "risk_label": risk_label,
                                "user_id": payload.user_id or "",
                                "session_id": payload.session_id or "",
                                "entities": context.get("entities", {}) if isinstance(context.get("entities"), dict) else {},
                            },
                        )
                        memory_signal["autosaved"] = True
                        memory_signal["saved_record_id"] = saved_id
                    else:
                        memory_signal["autosaved"] = False
                except Exception:
                    memory_signal["autosaved"] = False
                    memory_signal["autosave_error"] = "memory_add_failed"
                    errors.append("memory_add_failed")
            else:
                memory_signal["autosaved"] = False

        evidence_sorted = [
            item[1]
            for item in sorted(evidence_candidates, key=lambda row: row[0])
            if (item[1] or "").strip()
        ]
        evidence_limit = 4 if risk_level == "high" else 3
        normalized_evidence = _finalize_evidence(
            evidence_sorted,
            risk_label,
            confidence,
            max_items=evidence_limit,
        )
        actions = _ACTION_MAP.get(risk_label, _ACTION_MAP["social"])[:3]

        signals["event_id"] = event_id

        try:
            audit_text = "\n".join(part for part in [text, url or ""] if part).strip()
            redacted_text = redact_pii(audit_text) or "[EMPTY]"
            audit_event = {
                "event_id": event_id,
                "input_type": _input_type(source, has_url=bool(url)),
                "text_hash": sha256(redacted_text.encode("utf-8")).hexdigest(),
                "redacted_text_preview": redacted_text[:80],
                "risk_label": risk_label,
                "risk_level": risk_level,
                "confidence_raw": round(_safe_float(signals.get("confidence_raw", confidence)), 4),
                "confidence_calibrated": round(_safe_float(signals.get("confidence_calibrated", confidence)), 4),
                "key_signals_summary": _build_key_signals_summary(signals),
                "duration_ms": round((perf_counter() - started) * 1000.0, 2),
                "errors": _unique_keep_order(errors),
            }
            get_audit_logger().log_event(audit_event)
        except Exception:
            pass

        return AgentRouteResult(
            event_id=event_id,
            risk_label=risk_label,
            confidence=confidence,
            risk_level=risk_level,
            evidence=normalized_evidence,
            actions=actions,
            signals=signals,
        )

    def route_named(self, route: str, text: str, locale: str = "zh-TW") -> Any:
        normalized = (route or "").strip().lower()
        if normalized in {"memory", "memory_search"}:
            from app.agents.memory_store import get_memory_store

            return get_memory_store().search(text, k=get_settings().resolved_memory_top_k).model_dump()
        if normalized == "profiler":
            from app.agents.profiler import ProfilerAgent

            return ProfilerAgent().run_structured(text=text, locale=locale)
        if normalized in {"verifier", "verify"}:
            from app.agents.verifier.agent import VerifierAgent

            return VerifierAgent().run(text=text, locale=locale)
        raise ValueError(f"unsupported_route:{normalized or 'empty'}")
