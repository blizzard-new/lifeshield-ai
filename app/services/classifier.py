from dataclasses import dataclass

from app.core.risk_classifier_hf import get_hf_risk_classifier
from app.models.schemas import RiskType
from app.services.legacy_rule_classifier import LegacyRuleClassifier


@dataclass
class ClassifierResult:
    risk_type: RiskType
    risk_score: int
    matched_keywords: list[str]
    reason_signals: list[str]


class RiskClassifier:
    def __init__(self) -> None:
        self.hf_classifier = get_hf_risk_classifier()
        self.legacy_classifier = LegacyRuleClassifier()

    def classify(self, text: str, url: str | None = None) -> ClassifierResult:
        reason_signals: list[str] = []
        matched_keywords = self.legacy_classifier.extract_keywords(text)

        try:
            risk_type, confidence = self.hf_classifier.predict(text)
            risk_score = int(max(0, min(100, round(confidence * 100))))
            reason_signals.append(
                f"HF classifier predicted `{risk_type}` with confidence={confidence:.2f}"
            )
        except Exception:
            legacy = self.legacy_classifier.classify(text, url=url)
            risk_type = legacy.risk_type
            risk_score = legacy.risk_score
            matched_keywords = legacy.matched_keywords
            reason_signals.append("HF classifier unavailable, fallback to legacy rule-based classifier")
            reason_signals.extend(legacy.reason_signals[:2])

        url_signal = self.legacy_classifier.detect_url_signal(url)
        if url_signal:
            reason_signals.append(f"URL signal suggests `{url_signal}` risk")

        if not matched_keywords:
            matched_keywords = self.legacy_classifier.extract_keywords(text, risk_type=risk_type)

        return ClassifierResult(
            risk_type=risk_type,
            risk_score=risk_score,
            matched_keywords=matched_keywords[:8],
            reason_signals=reason_signals[:5],
        )

