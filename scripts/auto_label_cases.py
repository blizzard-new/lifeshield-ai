import argparse
import json
from pathlib import Path
import re
from typing import Any

try:
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
except Exception:
    torch = None
    AutoModelForSequenceClassification = None
    AutoTokenizer = None

LABELS = ["fake_news", "scam", "phishing", "job", "investment", "social"]

RULE_KEYWORDS: dict[str, list[str]] = {
    "fake_news": ["爆料", "震驚", "未證實", "官方隱瞞", "轉發", "分享出去"],
    "scam": ["中獎", "匯款", "轉帳", "退款", "客服", "gift card"],
    "phishing": ["點擊連結", "verify", "login", "otp", "密碼", "驗證碼"],
    "job": ["高薪", "日薪", "免經驗", "在家工作", "保證金", "培訓費"],
    "investment": ["投資群", "保證獲利", "翻倍", "老師帶單", "內線", "vip"],
    "social": ["幫我投票", "借錢", "朋友", "私訊", "line", "ig"],
}

RULE_PRIORITY = ["phishing", "scam", "investment", "job", "fake_news", "social"]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Auto-label sanitized public cases.")
    parser.add_argument("--input", default="data/sanitized_pool.jsonl")
    parser.add_argument("--output", default="data/labeled_pool.jsonl")
    parser.add_argument("--model_dir", default="artifacts/risk_classifier")
    parser.add_argument("--review_threshold", type=float, default=0.6)
    return parser.parse_args()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(f"Input file not found: {path}")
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


class HFPredictor:
    def __init__(self, model_dir: str) -> None:
        self.model = None
        self.tokenizer = None
        self.device = "cpu"
        self.loaded = False

        if AutoTokenizer is None or AutoModelForSequenceClassification is None or torch is None:
            return

        model_path = Path(model_dir)
        if not model_path.exists():
            return

        try:
            self.tokenizer = AutoTokenizer.from_pretrained(str(model_path))
            self.model = AutoModelForSequenceClassification.from_pretrained(str(model_path))
            self.device = "cuda" if torch.cuda.is_available() else "cpu"
            self.model.to(self.device)
            self.model.eval()
            self.loaded = True
        except Exception:
            self.loaded = False

    def predict(self, text: str) -> tuple[str, float]:
        if not self.loaded or self.model is None or self.tokenizer is None or torch is None:
            raise RuntimeError("HF model is unavailable.")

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

        return self.resolve_label(pred_id), confidence

    def resolve_label(self, pred_id: int) -> str:
        if self.model is None:
            return "social"
        id2label = getattr(self.model.config, "id2label", {})
        if isinstance(id2label, dict):
            if pred_id in id2label and str(id2label[pred_id]) in LABELS:
                return str(id2label[pred_id])
            if str(pred_id) in id2label and str(id2label[str(pred_id)]) in LABELS:
                return str(id2label[str(pred_id)])
        if 0 <= pred_id < len(LABELS):
            return LABELS[pred_id]
        return "social"


def rule_predict(text: str) -> tuple[str, float]:
    lowered = text.lower()
    scores: dict[str, int] = {}
    for label, keywords in RULE_KEYWORDS.items():
        hit = sum(1 for kw in keywords if kw.lower() in lowered)
        scores[label] = hit

    best_label = "social"
    best_score = -1
    for label in RULE_PRIORITY:
        if scores[label] > best_score:
            best_label = label
            best_score = scores[label]

    if best_score <= 0:
        best_label = "social"
    confidence = min(0.95, max(0.3, 0.45 + (best_score * 0.12)))
    return best_label, confidence


def main() -> None:
    args = parse_args()
    rows = read_jsonl(Path(args.input))
    threshold = float(args.review_threshold)
    if threshold <= 0 or threshold > 1:
        raise ValueError("--review_threshold must be in (0,1].")

    predictor = HFPredictor(model_dir=args.model_dir)
    using_hf = predictor.loaded

    labeled_rows: list[dict[str, Any]] = []
    for row in rows:
        text = str(row.get("text", "")).strip()
        if not text:
            continue
        if using_hf:
            label, confidence = predictor.predict(text)
            model_source = "hf"
        else:
            label, confidence = rule_predict(text)
            model_source = "rule_fallback"

        labeled_rows.append(
            {
                "source": str(row.get("source", "")),
                "url": str(row.get("url", "")),
                "fetched_at": str(row.get("fetched_at", "")),
                "text": text,
                "predicted_label": label,
                "confidence": round(float(confidence), 4),
                "needs_review": bool(confidence < threshold),
                "model_source": model_source,
            }
        )

    write_jsonl(Path(args.output), labeled_rows)
    print(f"input_rows={len(rows)}")
    print(f"output_rows={len(labeled_rows)}")
    print(f"model={'hf' if using_hf else 'rule_fallback'}")
    print(f"output={args.output}")


if __name__ == "__main__":
    main()

