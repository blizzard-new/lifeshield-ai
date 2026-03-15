from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.pipeline import analyze_pipeline
from app.models.schemas import AnalyzeRequest
from app.security.adversarial import AdversarialGenerator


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


def _build_payload(row: dict[str, Any], text_override: str | None = None) -> AnalyzeRequest:
    input_type = str(row.get("input_type", "text")).strip().lower()
    source = "image" if input_type == "ocr_text" else "text"
    text = text_override if text_override is not None else str(row.get("text", "")).strip()
    url = row.get("url")
    return AnalyzeRequest(text=text, url=str(url).strip() if url else None, source=source)


def _apply_attack(generator: AdversarialGenerator, text: str, mode: str) -> str:
    key = (mode or "").strip().lower()
    if key == "homoglyph":
        return generator.homoglyph_attack(text)
    if key == "emoji":
        return generator.emoji_injection(text)
    if key == "spacing":
        return generator.spacing_attack(text)
    if key == "noise":
        return generator.inject_noise(text)
    return text


async def main() -> None:
    parser = argparse.ArgumentParser(description="Run adversarial robustness evaluation")
    parser.add_argument("--dataset", default="data/test.jsonl")
    parser.add_argument("--output", default="reports/adversarial_report.json")
    parser.add_argument("--max-cases", type=int, default=80)
    args = parser.parse_args()

    dataset_path = (ROOT / args.dataset).resolve() if not Path(args.dataset).is_absolute() else Path(args.dataset)
    output_path = (ROOT / args.output).resolve() if not Path(args.output).is_absolute() else Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    rows = _load_dataset(dataset_path)[: max(1, int(args.max_cases))]
    generator = AdversarialGenerator(seed=42)
    attack_modes = ["homoglyph", "emoji", "spacing", "noise"]

    report: dict[str, Any] = {
        "dataset": str(dataset_path),
        "cases": len(rows),
        "attacks": {},
    }

    for mode in attack_modes:
        total = 0
        label_flips = 0
        score_drop_sum = 0.0
        details: list[dict[str, Any]] = []
        for idx, row in enumerate(rows):
            original_text = str(row.get("text", "")).strip()
            if not original_text:
                continue
            attacked_text = _apply_attack(generator, original_text, mode)
            base_result = await analyze_pipeline(_build_payload(row, original_text))
            adv_result = await analyze_pipeline(_build_payload(row, attacked_text))

            base_label = str(base_result.get("risk_type", base_result.get("risk_label", "social")))
            adv_label = str(adv_result.get("risk_type", adv_result.get("risk_label", "social")))
            base_score = float(base_result.get("risk_score", base_result.get("confidence", 0.0)) or 0.0)
            adv_score = float(adv_result.get("risk_score", adv_result.get("confidence", 0.0)) or 0.0)

            flipped = base_label != adv_label
            drop = abs(base_score - adv_score)
            total += 1
            label_flips += int(flipped)
            score_drop_sum += drop
            details.append(
                {
                    "id": str(row.get("id", idx)),
                    "base_label": base_label,
                    "adv_label": adv_label,
                    "base_score": round(base_score, 4),
                    "adv_score": round(adv_score, 4),
                    "score_drop": round(drop, 4),
                    "label_flip": flipped,
                }
            )

        flip_rate = (label_flips / total) if total else 0.0
        avg_drop = (score_drop_sum / total) if total else 0.0
        report["attacks"][mode] = {
            "total": total,
            "label_flip_rate": round(flip_rate, 4),
            "avg_score_drop": round(avg_drop, 4),
            "robust": bool(flip_rate <= 0.2 and avg_drop <= 0.2),
            "samples": details[:20],
        }

    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(output_path), "summary": report["attacks"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
