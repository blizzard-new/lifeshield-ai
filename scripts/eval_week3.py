from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import get_settings
from app.models.schemas import AnalyzeRequest, AnalyzeResult
from app.services.agent_router import AgentRouter

try:
    from app.routers.input.line import _build_risk_report_text
except Exception:
    _build_risk_report_text = None

CANONICAL_LABELS = ["fake_news", "scam", "phishing", "job", "investment", "social"]
LABEL_ALIAS = {
    "job_scam": "job",
    "job": "job",
    "romance": "social",
    "benign": "social",
    "investment": "investment",
    "phishing": "phishing",
    "social": "social",
    "scam": "scam",
    "fake_news": "fake_news",
}


def _normalize_label(value: str) -> str:
    key = (value or "").strip().lower()
    if not key:
        return "social"
    return LABEL_ALIAS.get(key, key)


def _safe_div(numerator: float, denominator: float) -> float:
    if denominator <= 0:
        return 0.0
    return numerator / denominator


def _build_payload(case: dict[str, Any]) -> AnalyzeRequest:
    input_type = str(case.get("input_type", "text")).strip().lower()
    source = "image" if input_type == "ocr_text" else "text"
    text = str(case.get("text", "")).strip() or "N/A"
    url = case.get("url")
    if url is not None:
        url = str(url).strip() or None
    return AnalyzeRequest(text=text, url=url, source=source)


def _build_reply_text(result: AnalyzeResult, max_chars: int) -> str:
    if _build_risk_report_text is not None:
        try:
            return _build_risk_report_text(result, max_chars=max_chars)
        except Exception:
            pass

    parts: list[str] = [
        f"risk={result.risk_level}, label={result.risk_label}, confidence={result.confidence:.2f}",
    ]
    if result.evidence:
        parts.append("evidence: " + " | ".join(result.evidence[:4]))
    if result.actions:
        parts.append("actions: " + " | ".join(result.actions[:3]))
    text = "\n".join(parts)
    return text[:max_chars]


def _extract_agent_flags(signals: dict[str, Any]) -> dict[str, tuple[bool, bool]]:
    classifier_signal = signals.get("classifier", {}) if isinstance(signals, dict) else {}
    url_signal = signals.get("url_heuristic", {}) if isinstance(signals, dict) else {}
    safe_signal = signals.get("safe_browsing", {}) if isinstance(signals, dict) else {}
    image_signal = signals.get("image_signal", {}) if isinstance(signals, dict) else {}
    fact_signal = signals.get("fact_check", {}) if isinstance(signals, dict) else {}
    memory_signal = signals.get("memory", {}) if isinstance(signals, dict) else {}
    pattern_signal = signals.get("pattern_engine", {}) if isinstance(signals, dict) else {}

    pattern_boost = 0.0
    if isinstance(pattern_signal, dict):
        try:
            pattern_boost = float(pattern_signal.get("pattern_boost", 0.0) or 0.0)
        except (TypeError, ValueError):
            pattern_boost = 0.0

    return {
        "classifier": (True, bool(classifier_signal)),
        "url_heuristic": (bool(url_signal.get("enabled", False)), bool(url_signal.get("suspect", False))),
        "safe_browsing": (
            bool(safe_signal.get("enabled", False)),
            bool(safe_signal.get("is_malicious", False)),
        ),
        "image_signal": (bool(image_signal.get("enabled", False)), bool(image_signal.get("hit", False))),
        "fact_check": (
            bool(fact_signal.get("enabled", False)),
            bool(fact_signal.get("has_related_claim", False)),
        ),
        "memory": (bool(memory_signal.get("enabled", False)), bool(memory_signal.get("hit", False))),
        "pattern_engine": (bool(pattern_signal.get("enabled", False)) if isinstance(pattern_signal, dict) else False, pattern_boost > 0.0),
    }


def _compute_metrics(y_true: list[str], y_pred: list[str], labels: list[str]) -> dict[str, Any]:
    total = len(y_true)
    correct = sum(1 for expected, predicted in zip(y_true, y_pred) if expected == predicted)
    accuracy = _safe_div(correct, total)

    per_label: dict[str, dict[str, float | int]] = {}
    macro_p = 0.0
    macro_r = 0.0
    macro_f1 = 0.0
    micro_tp = 0
    micro_fp = 0
    micro_fn = 0

    confusion: dict[str, dict[str, int]] = {
        expected: {predicted: 0 for predicted in labels}
        for expected in labels
    }
    for expected, predicted in zip(y_true, y_pred):
        confusion.setdefault(expected, {label: 0 for label in labels})
        if predicted not in confusion[expected]:
            confusion[expected][predicted] = 0
        confusion[expected][predicted] += 1

    for label in labels:
        tp = sum(1 for expected, predicted in zip(y_true, y_pred) if expected == label and predicted == label)
        fp = sum(1 for expected, predicted in zip(y_true, y_pred) if expected != label and predicted == label)
        fn = sum(1 for expected, predicted in zip(y_true, y_pred) if expected == label and predicted != label)
        support = sum(1 for expected in y_true if expected == label)

        precision = _safe_div(tp, tp + fp)
        recall = _safe_div(tp, tp + fn)
        f1 = _safe_div(2 * precision * recall, precision + recall) if (precision + recall) > 0 else 0.0

        per_label[label] = {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "support": support,
        }

        macro_p += precision
        macro_r += recall
        macro_f1 += f1

        micro_tp += tp
        micro_fp += fp
        micro_fn += fn

    label_count = max(1, len(labels))
    macro_precision = macro_p / label_count
    macro_recall = macro_r / label_count
    macro_f1_score = macro_f1 / label_count

    micro_precision = _safe_div(micro_tp, micro_tp + micro_fp)
    micro_recall = _safe_div(micro_tp, micro_tp + micro_fn)
    micro_f1_score = (
        _safe_div(2 * micro_precision * micro_recall, micro_precision + micro_recall)
        if (micro_precision + micro_recall) > 0
        else 0.0
    )

    return {
        "accuracy": round(accuracy, 4),
        "macro_precision": round(macro_precision, 4),
        "macro_recall": round(macro_recall, 4),
        "macro_f1": round(macro_f1_score, 4),
        "micro_precision": round(micro_precision, 4),
        "micro_recall": round(micro_recall, 4),
        "micro_f1": round(micro_f1_score, 4),
        "per_label_metrics": per_label,
        "confusion_matrix": confusion,
    }


def _print_confusion_matrix(labels: list[str], confusion: dict[str, dict[str, int]]) -> None:
    header = ["expected\\pred"] + labels
    widths = [max(len(col), 12) for col in header]

    def fmt_row(values: list[str]) -> str:
        return " | ".join(v.ljust(widths[idx]) for idx, v in enumerate(values))

    print("Confusion Matrix:")
    print(fmt_row(header))
    print("-" * len(fmt_row(header)))
    for expected in labels:
        row = [expected]
        for predicted in labels:
            row.append(str(confusion.get(expected, {}).get(predicted, 0)))
        print(fmt_row(row))


def main() -> None:
    dataset_path = ROOT / "data" / "eval" / "eval_cases.json"
    output_path = ROOT / "output" / "eval_report.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    raw = json.loads(dataset_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise RuntimeError("data/eval/eval_cases.json must be a list")

    settings = get_settings()
    max_reply_chars = min(settings.resolved_max_reply_text_chars, 900)
    router = AgentRouter()

    y_true: list[str] = []
    y_pred: list[str] = []
    confidence_by_pred: dict[str, list[float]] = defaultdict(list)
    confidence_by_expected: dict[str, list[float]] = defaultdict(list)
    evidence_lens: list[int] = []
    reply_lens: list[int] = []
    failures: list[dict[str, Any]] = []
    case_results: list[dict[str, Any]] = []

    agent_counters: dict[str, dict[str, int]] = {
        "classifier": {"enabled": 0, "hit": 0},
        "url_heuristic": {"enabled": 0, "hit": 0},
        "safe_browsing": {"enabled": 0, "hit": 0},
        "image_signal": {"enabled": 0, "hit": 0},
        "fact_check": {"enabled": 0, "hit": 0},
        "memory": {"enabled": 0, "hit": 0},
        "pattern_engine": {"enabled": 0, "hit": 0},
    }

    for row in raw:
        if not isinstance(row, dict):
            continue
        case_id = str(row.get("id", "")).strip() or "unknown"
        expected = _normalize_label(str(row.get("expected_label", "")).strip())
        try:
            payload = _build_payload(row)
            routed = router.route(payload)

            predicted = _normalize_label(routed.risk_label)
            confidence = float(routed.confidence)

            analyze_result = AnalyzeResult(
                risk_label=routed.risk_label,
                confidence=confidence,
                risk_level=routed.risk_level,
                evidence=routed.evidence,
                actions=routed.actions,
                signals=routed.signals,
            )
            reply_text = _build_reply_text(analyze_result, max_chars=max_reply_chars)
            evidence_len = len("\n".join(routed.evidence))
            reply_len = len(reply_text)

            y_true.append(expected)
            y_pred.append(predicted)
            confidence_by_pred[predicted].append(confidence)
            confidence_by_expected[expected].append(confidence)
            evidence_lens.append(evidence_len)
            reply_lens.append(reply_len)
            case_results.append(
                {
                    "id": case_id,
                    "input_type": row.get("input_type", "text"),
                    "expected_label": expected,
                    "predicted_label": predicted,
                    "confidence": round(confidence, 4),
                    "risk_level": routed.risk_level,
                    "evidence_len_chars": evidence_len,
                    "reply_len_chars": reply_len,
                }
            )

            for agent, (enabled, hit) in _extract_agent_flags(routed.signals).items():
                if enabled:
                    agent_counters[agent]["enabled"] += 1
                if hit:
                    agent_counters[agent]["hit"] += 1

            if expected != predicted:
                failures.append(
                    {
                        "id": case_id,
                        "expected": expected,
                        "predicted": predicted,
                        "confidence": round(confidence, 4),
                        "risk_level": routed.risk_level,
                    }
                )
        except Exception as exc:
            y_true.append(expected)
            y_pred.append("__error__")
            case_results.append(
                {
                    "id": case_id,
                    "input_type": row.get("input_type", "text"),
                    "expected_label": expected,
                    "predicted_label": "__error__",
                    "confidence": 0.0,
                    "risk_level": "low",
                    "evidence_len_chars": 0,
                    "reply_len_chars": 0,
                    "error": exc.__class__.__name__,
                }
            )
            failures.append(
                {
                    "id": case_id,
                    "expected": expected,
                    "predicted": "__error__",
                    "confidence": 0.0,
                    "error": exc.__class__.__name__,
                }
            )

    observed_labels = set(CANONICAL_LABELS)
    observed_labels.update(y_true)
    observed_labels.update(y_pred)
    labels = [label for label in CANONICAL_LABELS if label in observed_labels]
    for label in sorted(observed_labels):
        if label not in labels:
            labels.append(label)

    metrics = _compute_metrics(y_true=y_true, y_pred=y_pred, labels=labels)

    total = max(1, len(y_true))
    avg_evidence_len = _safe_div(sum(evidence_lens), len(evidence_lens)) if evidence_lens else 0.0
    avg_reply_len = _safe_div(sum(reply_lens), len(reply_lens)) if reply_lens else 0.0
    max_reply_len = max(reply_lens) if reply_lens else 0

    avg_confidence_by_pred = {
        label: round(_safe_div(sum(values), len(values)), 4)
        for label, values in confidence_by_pred.items()
    }
    avg_confidence_by_expected = {
        label: round(_safe_div(sum(values), len(values)), 4)
        for label, values in confidence_by_expected.items()
    }

    agent_hit_rates = {
        agent: {
            "enabled_rate": round(_safe_div(counter["enabled"], total), 4),
            "hit_rate": round(_safe_div(counter["hit"], total), 4),
            "enabled_count": counter["enabled"],
            "hit_count": counter["hit"],
        }
        for agent, counter in agent_counters.items()
    }

    failures_sorted = sorted(failures, key=lambda item: float(item.get("confidence", 0.0)), reverse=True)[:10]

    report = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "dataset_size": len(y_true),
        "accuracy": metrics["accuracy"],
        "macro_f1": metrics["macro_f1"],
        "micro_f1": metrics["micro_f1"],
        "macro_precision": metrics["macro_precision"],
        "macro_recall": metrics["macro_recall"],
        "micro_precision": metrics["micro_precision"],
        "micro_recall": metrics["micro_recall"],
        "per_label_metrics": metrics["per_label_metrics"],
        "confusion_matrix": {
            "labels": labels,
            "matrix": metrics["confusion_matrix"],
        },
        "avg_confidence_by_predicted_label": avg_confidence_by_pred,
        "avg_confidence_by_expected_label": avg_confidence_by_expected,
        "avg_evidence_len_chars": round(avg_evidence_len, 2),
        "avg_reply_len": round(avg_reply_len, 2),
        "max_reply_len": max_reply_len,
        "max_reply_limit": max_reply_chars,
        "avg_reply_len_within_limit": avg_reply_len <= max_reply_chars,
        "agent_hit_rates": agent_hit_rates,
        "case_results": case_results,
        "failures": failures_sorted,
    }

    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 72)
    print("Week3 Evaluation Summary")
    print(f"dataset_size={report['dataset_size']}")
    print(f"accuracy={report['accuracy']:.4f}")
    print(f"macro_f1={report['macro_f1']:.4f} micro_f1={report['micro_f1']:.4f}")
    print(f"avg_reply_len={report['avg_reply_len']:.2f} (limit={max_reply_chars})")
    print("Agent Hit Rates:")
    for agent, stats in agent_hit_rates.items():
        print(
            f"  - {agent}: enabled_rate={stats['enabled_rate']:.4f}, "
            f"hit_rate={stats['hit_rate']:.4f}"
        )
    _print_confusion_matrix(labels, metrics["confusion_matrix"])
    print(f"report_path={output_path}")
    print("=" * 72)


if __name__ == "__main__":
    main()
