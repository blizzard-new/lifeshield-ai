from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.agents.profiler_engine.schemas import PatternSpec, RuleSpec


DEFAULT_PATTERNS: dict[str, Any] = {
    "version": "patterns-v1",
    "patterns": [
        {
            "id": "kw_guaranteed_profit",
            "name": "Guaranteed profit language",
            "type": "keyword",
            "category": "investment",
            "severity": "high",
            "weight": 24.0,
            "keywords": ["guaranteed profit", "保證獲利", "稳赚不赔", "穩賺不賠", "no risk"],
            "examples": ["保證獲利 30%", "100% no risk investment"],
            "mitigation": "Do not transfer funds to personal accounts.",
            "references": ["https://165.npa.gov.tw"],
        },
        {
            "id": "re_otp_request",
            "name": "OTP request pattern",
            "type": "regex",
            "category": "credential_theft",
            "severity": "high",
            "weight": 28.0,
            "regex": "(?:otp|驗證碼|验证码|dynamic\\s*code|one\\s*time\\s*password)",
            "regex_flags": "i",
            "examples": ["請回傳 OTP", "Provide one time password"],
            "mitigation": "Never share one-time passwords.",
            "references": ["https://165.npa.gov.tw"],
        },
        {
            "id": "url_shortener",
            "name": "URL shortener usage",
            "type": "url_feature",
            "category": "url_risk",
            "severity": "medium",
            "weight": 12.0,
            "feature_key": "url.has_shortener",
            "op": "eq",
            "value": True,
            "examples": ["bit.ly/xxxx"],
            "mitigation": "Open links only from official domains.",
            "references": ["https://www.cisa.gov/news-events/news/avoiding-social-engineering-and-phishing-attacks"],
        },
        {
            "id": "conv_transfer_request",
            "name": "Transfer request in conversation",
            "type": "conversation_feature",
            "category": "money_request",
            "severity": "high",
            "weight": 20.0,
            "feature_key": "conv.transfer_request_count",
            "op": ">=",
            "value": 1,
            "examples": ["請先匯款", "transfer now"],
            "mitigation": "Stop and verify request through official channels.",
            "references": ["https://165.npa.gov.tw"],
        },
        {
            "id": "entity_money",
            "name": "Monetary entity evidence",
            "type": "entity_feature",
            "category": "entity_risk",
            "severity": "medium",
            "weight": 10.0,
            "feature_key": "entity.money_amount_count",
            "op": ">=",
            "value": 1,
            "examples": ["NT$ 5000"],
            "mitigation": "Verify payment requests before acting.",
            "references": ["https://165.npa.gov.tw"],
        },
    ],
}


DEFAULT_RULES: dict[str, Any] = {
    "version": "rules-v1",
    "rules": [
        {
            "id": "rule_transfer_and_otp",
            "name": "Transfer + OTP high-risk combo",
            "priority": 300,
            "cooldown_sec": 30,
            "exclusive_group": "primary_risk",
            "override": False,
            "conditions": {
                "all_pattern_ids": ["conv_transfer_request", "re_otp_request"],
                "min_pattern_hit_count": 2,
            },
            "action": {
                "risk_score_delta": 35,
                "labels": ["scam"],
                "reasons": ["Transfer request and OTP request appear together."],
                "recommended_actions": [
                    "Stop interaction and do not transfer funds.",
                    "Do not share OTP/password.",
                    "Call 165 anti-fraud hotline for verification.",
                ],
            },
        },
        {
            "id": "rule_guaranteed_profit",
            "name": "Guaranteed-profit investment risk",
            "priority": 220,
            "cooldown_sec": 60,
            "exclusive_group": "primary_risk",
            "override": False,
            "conditions": {
                "any_pattern_ids": ["kw_guaranteed_profit"],
                "min_pattern_hit_count": 1,
            },
            "action": {
                "risk_score_delta": 24,
                "labels": ["suspicious"],
                "reasons": ["Detected guaranteed-profit language."],
                "recommended_actions": [
                    "Do not trust guaranteed returns.",
                    "Check license and public records before investing.",
                ],
            },
        },
        {
            "id": "rule_url_shortener",
            "name": "Suspicious short-link usage",
            "priority": 180,
            "cooldown_sec": 20,
            "exclusive_group": "url_risk",
            "override": False,
            "conditions": {
                "any_pattern_ids": ["url_shortener"],
                "min_pattern_hit_count": 1,
            },
            "action": {
                "risk_score_delta": 12,
                "labels": ["suspicious"],
                "reasons": ["Short-link detected; true destination is obscured."],
                "recommended_actions": [
                    "Do not click unknown short links.",
                ],
            },
        },
        {
            "id": "rule_behavior_escalation",
            "name": "Behavior escalation trigger",
            "priority": 260,
            "cooldown_sec": 15,
            "exclusive_group": "behavior_risk",
            "override": False,
            "conditions": {
                "feature_thresholds": [
                    {"path": "behavior.transfer_otp_count_window", "op": ">=", "value": 2},
                ]
            },
            "action": {
                "risk_score_delta": 20,
                "labels": ["scam"],
                "reasons": ["Repeated transfer/OTP behavior in short window."],
                "recommended_actions": [
                    "Escalate to manual review or block sender.",
                ],
            },
        },
        {
            "id": "rule_override_safe_official",
            "name": "Official source safe override",
            "priority": 500,
            "cooldown_sec": 0,
            "exclusive_group": "primary_risk",
            "override": True,
            "conditions": {
                "feature_thresholds": [
                    {"path": "features.url.official_domain", "op": "eq", "value": True},
                    {"path": "features.conv.transfer_request_count", "op": "eq", "value": 0},
                    {"path": "features.conv.otp_request_count", "op": "eq", "value": 0},
                ],
            },
            "action": {
                "risk_score_delta": -20,
                "labels": ["safe"],
                "reasons": ["Official domain and no direct transfer/OTP request."],
                "recommended_actions": [
                    "Continue to verify source identity before sharing sensitive data.",
                ],
            },
        },
    ],
}


@dataclass
class _CacheState:
    mtime_ns: int
    version: str
    rows: list[dict[str, Any]]


class PatternRepository:
    def __init__(self, pattern_path: str | Path, rule_path: str | Path, hot_reload: bool = True) -> None:
        self.pattern_path = Path(pattern_path)
        self.rule_path = Path(rule_path)
        self.hot_reload = bool(hot_reload)
        self._pattern_cache: _CacheState | None = None
        self._rule_cache: _CacheState | None = None

    def get_patterns(self) -> tuple[list[PatternSpec], str]:
        cache = self._load_file(
            path=self.pattern_path,
            default_payload=DEFAULT_PATTERNS,
            field="patterns",
            cached=self._pattern_cache,
        )
        self._pattern_cache = cache
        output: list[PatternSpec] = []
        for row in cache.rows:
            try:
                output.append(PatternSpec.model_validate(row))
            except Exception:
                continue
        return output, cache.version

    def get_rules(self) -> tuple[list[RuleSpec], str]:
        cache = self._load_file(
            path=self.rule_path,
            default_payload=DEFAULT_RULES,
            field="rules",
            cached=self._rule_cache,
        )
        self._rule_cache = cache
        output: list[RuleSpec] = []
        for row in cache.rows:
            try:
                output.append(RuleSpec.model_validate(row))
            except Exception:
                continue
        output.sort(key=lambda item: item.priority, reverse=True)
        return output, cache.version

    def _load_file(
        self,
        *,
        path: Path,
        default_payload: dict[str, Any],
        field: str,
        cached: _CacheState | None,
    ) -> _CacheState:
        if (not self.hot_reload) and cached is not None:
            return cached

        if path.exists():
            mtime_ns = int(path.stat().st_mtime_ns)
            if cached is not None and cached.mtime_ns == mtime_ns:
                return cached

            payload = self._read_payload(path)
            if not isinstance(payload, dict):
                payload = default_payload
            rows = payload.get(field, [])
            if not isinstance(rows, list):
                rows = []
            version = str(payload.get("version", default_payload.get("version", "v1")))
            return _CacheState(mtime_ns=mtime_ns, version=version, rows=[row for row in rows if isinstance(row, dict)])

        # fallback to defaults when file does not exist
        fallback_rows = default_payload.get(field, [])
        return _CacheState(
            mtime_ns=-1,
            version=str(default_payload.get("version", "v1")),
            rows=[row for row in fallback_rows if isinstance(row, dict)] if isinstance(fallback_rows, list) else [],
        )

    def _read_payload(self, path: Path) -> Any:
        suffix = path.suffix.strip().lower()
        raw = path.read_text(encoding="utf-8-sig")
        if suffix in {".yaml", ".yml"}:
            try:
                import yaml  # type: ignore[import-not-found]
            except Exception:
                return None
            try:
                return yaml.safe_load(raw)
            except Exception:
                return None
        try:
            return json.loads(raw)
        except Exception:
            return None
