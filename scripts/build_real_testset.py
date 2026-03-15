import argparse
from collections import defaultdict
import json
from pathlib import Path
import random
from typing import Any

LABELS = ["fake_news", "scam", "phishing", "job", "investment", "social"]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build real-world test set from labeled pool.")
    parser.add_argument("--input", default="data/labeled_pool.jsonl")
    parser.add_argument("--reviewed", default="data/reviewed_pool.jsonl")
    parser.add_argument("--output", default="data/real_test.jsonl")
    parser.add_argument("--per_class", type=int, default=20)
    parser.add_argument("--min_confidence", type=float, default=0.6)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--strict", action="store_true")
    return parser.parse_args()


def read_jsonl(path: Path, required: bool) -> list[dict[str, Any]]:
    if not path.exists():
        if required:
            raise FileNotFoundError(f"File not found: {path}")
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            rows.append(json.loads(line))
    return rows


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def row_key(row: dict[str, Any]) -> tuple[str, str]:
    return (str(row.get("url", "")), str(row.get("text", "")))


def normalize_review_label(row: dict[str, Any]) -> str | None:
    for key in ("label", "review_label", "human_label", "final_label", "predicted_label"):
        value = row.get(key)
        if isinstance(value, str) and value in LABELS:
            return value
    return None


def approved_review(row: dict[str, Any]) -> bool:
    if "approved" not in row:
        return True
    return bool(row.get("approved"))


def build_from_labeled(
    labeled_rows: list[dict[str, Any]],
    reviewed_rows: list[dict[str, Any]],
    per_class: int,
    min_confidence: float,
    seed: int,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    rng = random.Random(seed)

    reviewed_map: dict[tuple[str, str], dict[str, Any]] = {
        row_key(item): item for item in reviewed_rows
    }

    by_label_high: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_label_low: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_label_reviewed: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for row in labeled_rows:
        label = str(row.get("predicted_label", ""))
        if label not in LABELS:
            continue
        confidence = float(row.get("confidence", 0.0))
        needs_review = bool(row.get("needs_review", False))
        review_row = reviewed_map.get(row_key(row))

        if review_row is not None and approved_review(review_row):
            review_label = normalize_review_label(review_row)
            if review_label in LABELS:
                merged = dict(row)
                merged["predicted_label"] = review_label
                merged["needs_review"] = False
                merged["selection_reason"] = "reviewed_confirmation"
                by_label_reviewed[review_label].append(merged)
                continue

        if not needs_review and confidence >= min_confidence:
            row_copy = dict(row)
            row_copy["selection_reason"] = "high_confidence_auto"
            by_label_high[label].append(row_copy)
        else:
            row_copy = dict(row)
            row_copy["selection_reason"] = "needs_review_or_low_confidence"
            by_label_low[label].append(row_copy)

    selected: list[dict[str, Any]] = []
    missing: dict[str, int] = {}
    seen_keys: set[tuple[str, str]] = set()

    for label in LABELS:
        chosen: list[dict[str, Any]] = []

        high = sorted(by_label_high[label], key=lambda x: float(x.get("confidence", 0.0)), reverse=True)
        reviewed = sorted(by_label_reviewed[label], key=lambda x: float(x.get("confidence", 0.0)), reverse=True)
        low = sorted(by_label_low[label], key=lambda x: float(x.get("confidence", 0.0)), reverse=True)

        for pool in (high, reviewed, low):
            for item in pool:
                key = row_key(item)
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                chosen.append(item)
                if len(chosen) >= per_class:
                    break
            if len(chosen) >= per_class:
                break

        if len(chosen) < per_class:
            missing[label] = per_class - len(chosen)

        for item in chosen[:per_class]:
            selected.append(
                {
                    "text": str(item.get("text", "")),
                    "label": label,
                    "source": str(item.get("source", "")),
                    "url": str(item.get("url", "")),
                    "fetched_at": str(item.get("fetched_at", "")),
                    "confidence": float(item.get("confidence", 0.0)),
                    "needs_review": bool(item.get("needs_review", False)),
                    "selection_reason": str(item.get("selection_reason", "")),
                }
            )

    rng.shuffle(selected)
    return selected, missing


def main() -> None:
    args = parse_args()
    if args.per_class <= 0:
        raise ValueError("--per_class must be > 0")
    if args.min_confidence <= 0 or args.min_confidence > 1:
        raise ValueError("--min_confidence must be in (0,1].")

    labeled_rows = read_jsonl(Path(args.input), required=True)
    reviewed_rows = read_jsonl(Path(args.reviewed), required=False)

    selected, missing = build_from_labeled(
        labeled_rows=labeled_rows,
        reviewed_rows=reviewed_rows,
        per_class=args.per_class,
        min_confidence=float(args.min_confidence),
        seed=args.seed,
    )
    write_jsonl(Path(args.output), selected)

    print(f"input_rows={len(labeled_rows)}")
    print(f"reviewed_rows={len(reviewed_rows)}")
    print(f"output_rows={len(selected)}")
    print(f"output={args.output}")

    if missing:
        print(f"missing_per_class={missing}")
        print(
            "hint=collect more public cases or add reviewed labels in data/reviewed_pool.jsonl "
            "to fully satisfy per_class."
        )
        if args.strict:
            raise RuntimeError(f"Not enough samples to satisfy per_class={args.per_class}: {missing}")


if __name__ == "__main__":
    main()

