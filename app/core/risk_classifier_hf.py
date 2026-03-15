from functools import lru_cache
from pathlib import Path
from typing import cast

from app.core.config import get_settings
from app.models.schemas import RiskType
from app.services.legacy_rule_classifier import RISK_LABELS

try:
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
except Exception:
    torch = None
    AutoModelForSequenceClassification = None
    AutoTokenizer = None


class HFRiskClassifier:
    def __init__(self, model_dir: str | None = None) -> None:
        settings = get_settings()
        self.model_dir = Path(model_dir or settings.resolved_risk_model_dir)
        self.model = None
        self.tokenizer = None
        self.device = "cpu"
        self.load_error: str | None = None
        self.loaded = False
        self._load()

    def _load(self) -> None:
        if AutoTokenizer is None or AutoModelForSequenceClassification is None or torch is None:
            self.load_error = "transformers/torch is not available"
            return
        if not self.model_dir.exists():
            self.load_error = f"model directory not found: {self.model_dir}"
            return

        try:
            self.tokenizer = AutoTokenizer.from_pretrained(str(self.model_dir))
            self.model = AutoModelForSequenceClassification.from_pretrained(str(self.model_dir))
            self.device = "cuda" if torch.cuda.is_available() else "cpu"
            self.model.to(self.device)
            self.model.eval()
            self.loaded = True
        except Exception as exc:
            self.load_error = f"failed to load model from {self.model_dir}: {exc}"
            self.loaded = False

    def predict(self, text: str) -> tuple[RiskType, float]:
        if not self.loaded or self.model is None or self.tokenizer is None or torch is None:
            raise RuntimeError(self.load_error or "HF model is not loaded")

        with torch.no_grad():
            inputs = self.tokenizer(
                text,
                return_tensors="pt",
                truncation=True,
                max_length=256,
            )
            inputs = {key: value.to(self.device) for key, value in inputs.items()}
            logits = self.model(**inputs).logits
            probs = torch.nn.functional.softmax(logits, dim=-1)[0]
            pred_id = int(torch.argmax(probs).item())
            confidence = float(probs[pred_id].item())

        return self._resolve_label(pred_id), confidence

    def _resolve_label(self, pred_id: int) -> RiskType:
        id2label = getattr(getattr(self.model, "config", None), "id2label", {}) if self.model else {}
        label: str | None = None
        if isinstance(id2label, dict):
            if pred_id in id2label:
                label = str(id2label[pred_id])
            elif str(pred_id) in id2label:
                label = str(id2label[str(pred_id)])

        if not label and 0 <= pred_id < len(RISK_LABELS):
            label = RISK_LABELS[pred_id]
        if label not in RISK_LABELS:
            label = "social"
        return cast(RiskType, label)


@lru_cache
def get_hf_risk_classifier() -> HFRiskClassifier:
    return HFRiskClassifier()

