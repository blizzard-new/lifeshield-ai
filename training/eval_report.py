import json
import os
from pathlib import Path
import sys
import time

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score
from tqdm import tqdm

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.services.legacy_rule_classifier import LegacyRuleClassifier, RISK_LABELS

try:
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
except Exception as exc:
    raise RuntimeError(
        "transformers/torch is required for eval_report.py. "
        "Install requirements-train.txt first."
    ) from exc

LABELS = list(RISK_LABELS)
LABEL2ID = {label: idx for idx, label in enumerate(LABELS)}


def _load_test_data(test_file: str) -> tuple[list[str], list[str]]:
    df = pd.read_json(test_file, lines=True)
    if "text" not in df.columns or "label" not in df.columns:
        raise ValueError("test.jsonl must include `text` and `label` columns")

    texts = df["text"].astype(str).tolist()
    labels = df["label"].astype(str).tolist()

    unknown = sorted({label for label in labels if label not in LABEL2ID})
    if unknown:
        raise ValueError(f"Unknown labels in test file: {unknown}")

    if not texts:
        raise ValueError("test dataset is empty")

    return texts, labels


class HFEvaluator:
    def __init__(self, model_dir: str) -> None:
        self.tokenizer = AutoTokenizer.from_pretrained(model_dir)
        self.model = AutoModelForSequenceClassification.from_pretrained(model_dir)
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.model.to(self.device)
        self.model.eval()

    def predict(self, text: str) -> tuple[str, float]:
        with torch.no_grad():
            encoded = self.tokenizer(
                text,
                return_tensors="pt",
                truncation=True,
                max_length=256,
            )
            encoded = {k: v.to(self.device) for k, v in encoded.items()}
            logits = self.model(**encoded).logits
            probs = torch.nn.functional.softmax(logits, dim=-1)[0]
            pred_id = int(torch.argmax(probs).item())
            confidence = float(probs[pred_id].item())

        label = self._resolve_label(pred_id)
        return label, confidence

    def _resolve_label(self, pred_id: int) -> str:
        id2label = getattr(self.model.config, "id2label", {})
        if isinstance(id2label, dict):
            if pred_id in id2label:
                label = str(id2label[pred_id])
                if label in LABEL2ID:
                    return label
            if str(pred_id) in id2label:
                label = str(id2label[str(pred_id)])
                if label in LABEL2ID:
                    return label
        if 0 <= pred_id < len(LABELS):
            return LABELS[pred_id]
        return "social"


def _compute_metrics(y_true: list[str], y_pred: list[str]) -> dict[str, object]:
    accuracy = accuracy_score(y_true, y_pred)
    macro_f1 = f1_score(y_true, y_pred, average="macro", zero_division=0)
    report = classification_report(
        y_true,
        y_pred,
        labels=LABELS,
        output_dict=True,
        zero_division=0,
    )
    per_class = {
        label: {
            "precision": float(report[label]["precision"]),
            "recall": float(report[label]["recall"]),
            "f1": float(report[label]["f1-score"]),
            "support": int(report[label]["support"]),
        }
        for label in LABELS
    }
    return {
        "accuracy": float(accuracy),
        "macro_f1": float(macro_f1),
        "per_class": per_class,
    }


def _save_metrics(path: Path, metrics: dict[str, object]) -> None:
    path.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")


def _save_confusion_matrix(
    y_true: list[str],
    y_pred: list[str],
    output_path: Path,
    title: str,
) -> None:
    cm = confusion_matrix(y_true, y_pred, labels=LABELS)
    fig, ax = plt.subplots(figsize=(8, 6))
    im = ax.imshow(cm, interpolation="nearest", cmap=plt.cm.Blues)
    fig.colorbar(im, ax=ax)
    ax.set(
        xticks=np.arange(len(LABELS)),
        yticks=np.arange(len(LABELS)),
        xticklabels=LABELS,
        yticklabels=LABELS,
        ylabel="True Label",
        xlabel="Predicted Label",
        title=title,
    )
    plt.setp(ax.get_xticklabels(), rotation=45, ha="right", rotation_mode="anchor")

    for i in range(cm.shape[0]):
        for j in range(cm.shape[1]):
            ax.text(j, i, str(cm[i, j]), ha="center", va="center", color="black")

    fig.tight_layout()
    fig.savefig(output_path, dpi=180)
    plt.close(fig)


def _measure_latency(
    predict_fn,
    texts: list[str],
    runs: int = 100,
) -> dict[str, float]:
    durations_ms: list[float] = []
    for idx in tqdm(range(runs), desc="Latency benchmark", ncols=80):
        sample = texts[idx % len(texts)]
        start = time.perf_counter()
        predict_fn(sample)
        durations_ms.append((time.perf_counter() - start) * 1000)

    return {
        "mean_ms": float(np.mean(durations_ms)),
        "median_ms": float(np.median(durations_ms)),
        "p95_ms": float(np.percentile(durations_ms, 95)),
    }


def _save_latency(path: Path, stats: dict[str, float]) -> None:
    content = (
        f"mean_ms={stats['mean_ms']:.4f}\n"
        f"median_ms={stats['median_ms']:.4f}\n"
        f"p95_ms={stats['p95_ms']:.4f}\n"
        "runs=100\n"
    )
    path.write_text(content, encoding="utf-8")


def main() -> None:
    out_dir = Path(os.getenv("OUT_DIR", "artifacts/risk_classifier"))
    test_file = os.getenv("TEST_FILE", "data/test.jsonl")

    if not out_dir.exists():
        raise FileNotFoundError(f"Model directory does not exist: {out_dir}")

    texts, y_true = _load_test_data(test_file)

    hf = HFEvaluator(str(out_dir))
    y_pred: list[str] = []
    for text in tqdm(texts, desc="HF inference", ncols=80):
        label, _ = hf.predict(text)
        y_pred.append(label)

    metrics = _compute_metrics(y_true, y_pred)
    _save_metrics(out_dir / "metrics.json", metrics)
    _save_confusion_matrix(
        y_true=y_true,
        y_pred=y_pred,
        output_path=out_dir / "confusion_matrix.png",
        title="Risk Classifier Confusion Matrix",
    )
    latency = _measure_latency(lambda sample: hf.predict(sample), texts, runs=100)
    _save_latency(out_dir / "latency_ms.txt", latency)

    baseline = LegacyRuleClassifier()
    baseline_pred = [baseline.predict_label(text) for text in texts]
    baseline_metrics = _compute_metrics(y_true, baseline_pred)
    _save_metrics(out_dir / "baseline_metrics.json", baseline_metrics)
    _save_confusion_matrix(
        y_true=y_true,
        y_pred=baseline_pred,
        output_path=out_dir / "baseline_confusion_matrix.png",
        title="Baseline Confusion Matrix",
    )
    baseline_latency = _measure_latency(
        lambda sample: baseline.predict_label(sample),
        texts,
        runs=100,
    )
    _save_latency(out_dir / "baseline_latency_ms.txt", baseline_latency)

    print("Saved artifacts:")
    print(f"- {out_dir / 'metrics.json'}")
    print(f"- {out_dir / 'confusion_matrix.png'}")
    print(f"- {out_dir / 'latency_ms.txt'}")
    print(f"- {out_dir / 'baseline_metrics.json'}")
    print(f"- {out_dir / 'baseline_confusion_matrix.png'}")
    print(f"- {out_dir / 'baseline_latency_ms.txt'}")

    print("\n=== HF Metrics ===")
    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    print("\n=== Baseline Metrics ===")
    print(json.dumps(baseline_metrics, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
