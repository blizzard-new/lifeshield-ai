from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from time import perf_counter
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.pipeline import analyze_pipeline
from app.models.schemas import AnalyzeRequest

CANONICAL_LABELS = ["fake_news", "scam", "phishing", "job", "investment", "social"]
LABEL_ALIAS = {
    "job_scam": "job",
    "romance": "social",
    "benign": "social",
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


def _load_dataset(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8-sig").strip()
    if path.suffix.lower() == ".jsonl":
        rows: list[dict[str, Any]] = []
        for line in text.splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if isinstance(row, dict):
                rows.append(row)
        return rows
    raw = json.loads(text or "[]")
    return [row for row in raw if isinstance(row, dict)] if isinstance(raw, list) else []


def _build_payload(row: dict[str, Any]) -> AnalyzeRequest:
    input_type = str(row.get("input_type", "text")).strip().lower()
    source = "image" if input_type == "ocr_text" else "text"
    text = str(row.get("text", "")).strip()
    url = row.get("url")
    return AnalyzeRequest(text=text, url=str(url).strip() if url else None, source=source)


def _metrics(y_true: list[str], y_pred: list[str]) -> dict[str, float]:
    labels = sorted(set(CANONICAL_LABELS + y_true + y_pred))
    total = len(y_true)
    accuracy = _safe_div(sum(1 for t, p in zip(y_true, y_pred) if t == p), total)

    macro_p = 0.0
    macro_r = 0.0
    macro_f1 = 0.0
    for label in labels:
        tp = sum(1 for t, p in zip(y_true, y_pred) if t == label and p == label)
        fp = sum(1 for t, p in zip(y_true, y_pred) if t != label and p == label)
        fn = sum(1 for t, p in zip(y_true, y_pred) if t == label and p != label)
        precision = _safe_div(tp, tp + fp)
        recall = _safe_div(tp, tp + fn)
        f1 = _safe_div(2 * precision * recall, precision + recall) if (precision + recall) > 0 else 0.0
        macro_p += precision
        macro_r += recall
        macro_f1 += f1

    denom = max(1, len(labels))
    return {
        "accuracy": round(accuracy, 6),
        "precision": round(macro_p / denom, 6),
        "recall": round(macro_r / denom, 6),
        "macro_f1": round(macro_f1 / denom, 6),
    }


def _confusion(y_true: list[str], y_pred: list[str]) -> tuple[list[str], list[list[int]]]:
    labels = sorted(set(CANONICAL_LABELS + y_true + y_pred))
    index = {label: idx for idx, label in enumerate(labels)}
    matrix = [[0 for _ in labels] for _ in labels]
    for t, p in zip(y_true, y_pred):
        matrix[index[t]][index[p]] += 1
    return labels, matrix


def _save_confusion_png(labels: list[str], matrix: list[list[int]], path: Path) -> None:
    import matplotlib.pyplot as plt
    import numpy as np

    arr = np.array(matrix, dtype=int)
    fig, ax = plt.subplots(figsize=(8, 6))
    im = ax.imshow(arr, cmap="Blues")
    ax.set_xticks(range(len(labels)))
    ax.set_xticklabels(labels, rotation=45, ha="right")
    ax.set_yticks(range(len(labels)))
    ax.set_yticklabels(labels)
    ax.set_xlabel("Predicted")
    ax.set_ylabel("True")
    ax.set_title("Confusion Matrix")

    for i in range(arr.shape[0]):
        for j in range(arr.shape[1]):
            ax.text(j, i, str(arr[i, j]), ha="center", va="center", color="black", fontsize=8)
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=180)
    plt.close(fig)


async def main() -> None:
    parser = argparse.ArgumentParser(description="Run full evaluation with analyze_pipeline")
    parser.add_argument("--dataset", default="data/test.jsonl")
    parser.add_argument("--report", default="reports/eval_report.json")
    parser.add_argument("--cm", default="reports/confusion_matrix.png")
    args = parser.parse_args()

    dataset_path = (ROOT / args.dataset).resolve() if not Path(args.dataset).is_absolute() else Path(args.dataset)
    report_path = (ROOT / args.report).resolve() if not Path(args.report).is_absolute() else Path(args.report)
    cm_path = (ROOT / args.cm).resolve() if not Path(args.cm).is_absolute() else Path(args.cm)
    report_path.parent.mkdir(parents=True, exist_ok=True)

    rows = _load_dataset(dataset_path)
    y_true: list[str] = []
    y_pred: list[str] = []
    latencies_ms: list[float] = []

    for row in rows:
        expected = _normalize_label(str(row.get("expected_label", row.get("label", "social"))))
        payload = _build_payload(row)
        t0 = perf_counter()
        result = await analyze_pipeline(payload)
        latencies_ms.append((perf_counter() - t0) * 1000.0)
        predicted = _normalize_label(str(result.get("risk_type", result.get("risk_label", "social"))))
        y_true.append(expected)
        y_pred.append(predicted)

    metrics = _metrics(y_true, y_pred)
    labels, matrix = _confusion(y_true, y_pred)
    _save_confusion_png(labels, matrix, cm_path)

    sorted_lat = sorted(latencies_ms)
    p95_idx = min(len(sorted_lat) - 1, max(0, int(len(sorted_lat) * 0.95) - 1)) if sorted_lat else 0
    latency = {
        "avg_ms": round(_safe_div(sum(latencies_ms), len(latencies_ms)), 3),
        "p95_ms": round(sorted_lat[p95_idx], 3) if sorted_lat else 0.0,
        "max_ms": round(max(latencies_ms), 3) if latencies_ms else 0.0,
    }

    report = {
        "dataset": str(dataset_path),
        "size": len(rows),
        "accuracy": metrics["accuracy"],
        "precision": metrics["precision"],
        "recall": metrics["recall"],
        "macro_f1": metrics["macro_f1"],
        "latency": latency,
        "labels": labels,
        "confusion_matrix": matrix,
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"report": str(report_path), "confusion_matrix": str(cm_path), **metrics, "latency": latency}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
