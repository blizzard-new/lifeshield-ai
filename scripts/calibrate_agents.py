from __future__ import annotations

import argparse
import asyncio
import json
from itertools import product
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.fusion_engine import combine as fusion_combine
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


def _macro_f1(y_true: list[str], y_pred: list[str]) -> float:
    labels = sorted(set(CANONICAL_LABELS + y_true + y_pred))
    f1_sum = 0.0
    for label in labels:
        tp = sum(1 for t, p in zip(y_true, y_pred) if t == label and p == label)
        fp = sum(1 for t, p in zip(y_true, y_pred) if t != label and p == label)
        fn = sum(1 for t, p in zip(y_true, y_pred) if t == label and p != label)
        precision = _safe_div(tp, tp + fp)
        recall = _safe_div(tp, tp + fn)
        f1 = _safe_div(2 * precision * recall, precision + recall) if (precision + recall) > 0 else 0.0
        f1_sum += f1
    return f1_sum / max(1, len(labels))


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


async def _run_all(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for row in rows:
        payload = _build_payload(row)
        result = await analyze_pipeline(payload)
        output.append(
            {
                "expected": _normalize_label(str(row.get("expected_label", row.get("label", "social")))),
                "sentinel": result.get("agents", {}).get("sentinel", {}),
                "router": {
                    "profiler": result.get("agents", {}).get("profiler", {}),
                    "verifier": result.get("agents", {}).get("verifier", {}),
                    "tracker": result.get("agents", {}).get("tracker", {}),
                },
            }
        )
    return output


def _weight_grid() -> list[dict[str, float]]:
    space = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6]
    out: list[dict[str, float]] = []
    for ws, wp, wv in product(space, repeat=3):
        wt = round(1.0 - ws - wp - wv, 4)
        if wt < 0.0:
            continue
        if wt > 0.6:
            continue
        out.append({"sentinel": ws, "profiler": wp, "verifier": wv, "tracker": wt})
    return out


async def main() -> None:
    parser = argparse.ArgumentParser(description="Grid-search agent fusion weights")
    parser.add_argument("--dataset", default="data/eval/eval_cases.json")
    parser.add_argument("--output", default="reports/best_weights.json")
    args = parser.parse_args()

    dataset_path = (ROOT / args.dataset).resolve() if not Path(args.dataset).is_absolute() else Path(args.dataset)
    output_path = (ROOT / args.output).resolve() if not Path(args.output).is_absolute() else Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    rows = _load_dataset(dataset_path)
    cached = await _run_all(rows)
    grid = _weight_grid()

    best_f1 = -1.0
    best_weights = None
    for weights in grid:
        y_true: list[str] = []
        y_pred: list[str] = []
        for row in cached:
            fused = fusion_combine(row["sentinel"], row["router"], weights=weights)
            y_true.append(str(row["expected"]))
            y_pred.append(_normalize_label(str(fused.get("risk_type", "social"))))
        f1 = _macro_f1(y_true, y_pred)
        if f1 > best_f1:
            best_f1 = f1
            best_weights = weights

    report = {
        "dataset": str(dataset_path),
        "cases": len(cached),
        "macro_f1": round(best_f1, 6),
        "best_weights": best_weights or {},
        "grid_size": len(grid),
    }
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
