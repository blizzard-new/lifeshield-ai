from dataclasses import dataclass
import re
from urllib.parse import urlparse

from app.models.schemas import RiskType

RISK_LABELS: list[RiskType] = [
    "fake_news",
    "scam",
    "phishing",
    "job",
    "investment",
    "social",
]


@dataclass
class LegacyClassifierResult:
    risk_type: RiskType
    risk_score: int
    matched_keywords: list[str]
    reason_signals: list[str]


class LegacyRuleClassifier:
    KEYWORDS: dict[RiskType, list[str]] = {
        "fake_news": [
            "\u7206\u6599",
            "\u9707\u9a5a",
            "\u672a\u8b49\u5be6",
            "\u5b98\u65b9\u96b1\u779e",
            "\u8f49\u767c",
            "\u5206\u4eab\u51fa\u53bb",
            "conspiracy",
        ],
        "scam": [
            "\u4e2d\u734e",
            "\u532f\u6b3e",
            "\u8f49\u5e33",
            "gift card",
            "\u9000\u6b3e",
            "\u5ba2\u670d",
        ],
        "phishing": [
            "\u9ede\u64ca\u9023\u7d50",
            "login",
            "verify",
            "otp",
            "\u5bc6\u78bc",
            "\u9a57\u8b49\u78bc",
        ],
        "job": [
            "\u9ad8\u85aa",
            "\u65e5\u85aa",
            "\u514d\u7d93\u9a57",
            "\u5728\u5bb6\u5de5\u4f5c",
            "\u5237\u55ae",
            "\u4fdd\u8b49\u91d1",
            "\u57f9\u8a13\u8cbb",
        ],
        "investment": [
            "\u6295\u8cc7\u7fa4",
            "\u4fdd\u8b49\u7372\u5229",
            "\u7ffb\u500d",
            "\u8001\u5e2b\u5e36\u55ae",
            "\u5167\u7dda",
            "\u865b\u64ec\u8ca8\u5e63",
            "vip",
            "btc",
        ],
        "social": [
            "\u5e6b\u6211\u6295\u7968",
            "\u501f\u9322",
            "\u670b\u53cb",
            "\u79c1\u8a0a",
            "line",
            "ig",
        ],
    }
    PRIORITY: list[RiskType] = [
        "phishing",
        "scam",
        "investment",
        "job",
        "fake_news",
        "social",
    ]
    BASE_SCORE: dict[RiskType, int] = {
        "fake_news": 35,
        "scam": 60,
        "phishing": 65,
        "job": 45,
        "investment": 55,
        "social": 20,
    }
    URGENCY_TERMS = [
        "\u7acb\u5373",
        "\u99ac\u4e0a",
        "urgent",
        "now",
        "\u9650\u6642",
        "\u6700\u5f8c\u6a5f\u6703",
        "24\u5c0f\u6642",
    ]

    def classify(self, text: str, url: str | None = None) -> LegacyClassifierResult:
        lowered = text.lower()
        counts: dict[RiskType, int] = {}
        matched_by_type: dict[RiskType, list[str]] = {}
        reason_signals: list[str] = []

        for risk_type, keywords in self.KEYWORDS.items():
            matched = [kw for kw in keywords if kw.lower() in lowered]
            matched_by_type[risk_type] = matched
            counts[risk_type] = len(matched)

        url_signal = self.detect_url_signal(url)
        if url_signal:
            counts[url_signal] += 1
            matched_by_type[url_signal].append("suspicious_url")
            reason_signals.append(f"URL signal suggests {url_signal}")

        best_type: RiskType = "social"
        best_count = -1
        for risk_type in self.PRIORITY:
            if counts[risk_type] > best_count:
                best_type = risk_type
                best_count = counts[risk_type]

        if best_count <= 0:
            best_type = "social"
            reason_signals.append("No strong category keywords, fallback to social")
        else:
            reason_signals.append(f"Matched {best_count} keyword signals for {best_type}")

        score = self._score(
            risk_type=best_type,
            hit_count=max(best_count, 0),
            lowered_text=lowered,
            has_url=bool(url),
        )

        return LegacyClassifierResult(
            risk_type=best_type,
            risk_score=score,
            matched_keywords=matched_by_type[best_type][:8],
            reason_signals=reason_signals,
        )

    def predict_label(self, text: str, url: str | None = None) -> RiskType:
        return self.classify(text, url=url).risk_type

    def extract_keywords(self, text: str, risk_type: RiskType | None = None) -> list[str]:
        lowered = text.lower()
        if risk_type:
            return [kw for kw in self.KEYWORDS[risk_type] if kw.lower() in lowered][:8]

        matched: list[str] = []
        for label in RISK_LABELS:
            matched.extend([kw for kw in self.KEYWORDS[label] if kw.lower() in lowered])

        deduped: list[str] = []
        seen: set[str] = set()
        for item in matched:
            if item not in seen:
                seen.add(item)
                deduped.append(item)
        return deduped[:8]

    def _score(
        self,
        risk_type: RiskType,
        hit_count: int,
        lowered_text: str,
        has_url: bool,
    ) -> int:
        score = self.BASE_SCORE[risk_type] + (hit_count * 12)
        if any(term in lowered_text for term in self.URGENCY_TERMS):
            score += 8
        if has_url:
            score += 5
        if risk_type in {"phishing", "scam"} and any(
            token in lowered_text
            for token in ["otp", "\u5bc6\u78bc", "\u8f49\u5e33", "\u532f\u6b3e", "\u9a57\u8b49\u78bc"]
        ):
            score += 10
        return max(0, min(100, int(score)))

    def detect_url_signal(self, url: str | None) -> RiskType | None:
        if not url:
            return None
        parsed = urlparse(url)
        host = parsed.netloc.lower()
        lowered_url = url.lower()

        if not host:
            return None
        if re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", host):
            return "phishing"
        if host.count(".") > 3 or "@" in host or "--" in host:
            return "phishing"
        if any(token in host for token in ["login", "secure", "verify", "bank"]):
            return "phishing"
        if any(token in lowered_url for token in ["airdrop", "bonus", "gift", "free"]):
            return "scam"
        if any(token in lowered_url for token in ["telegram", "line.me", "discord.gg"]):
            return "investment"
        return None

