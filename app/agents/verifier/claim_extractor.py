from __future__ import annotations

import importlib
import os
import re

from app.agents.verifier.schemas import Claim

_SENTENCE_SPLIT_RE = re.compile(r"[。！？!?;\n\r]+")
_URL_RE = re.compile(r"https?://[^\s]+", re.IGNORECASE)
_MONEY_RE = re.compile(r"\b(?:nt\$?|twd|usd|\$)\s?\d[\d,]*(?:\.\d+)?\b", re.IGNORECASE)
_OTP_RE = re.compile(
    r"\b(?:otp|one[\s-]?time[\s-]?password|驗證碼|验证码|動態碼|动态码|安全碼|安全码)\b",
    re.IGNORECASE,
)
_ACCOUNT_RE = re.compile(r"\b\d{3,}(?:[-\s]\d{2,})+\b")
_LINE_RE = re.compile(r"(?:line\s*id\s*[:：]?\s*@?[a-z0-9._-]+|@[a-z0-9._-]{4,})", re.IGNORECASE)

_CLAIM_TYPE_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    (
        "transfer_request",
        (
            "匯款",
            "轉帳",
            "轉賬",
            "入金",
            "充值",
            "deposit",
            "wire",
            "bank transfer",
            "先付款",
        ),
    ),
    (
        "link_click_request",
        (
            "點連結",
            "點擊",
            "點此",
            "開啟網址",
            "verify link",
            "click link",
            "tap here",
        ),
    ),
    (
        "credential_request",
        (
            "驗證碼",
            "验证码",
            "帳號密碼",
            "账号密码",
            "otp",
            "password",
            "pin code",
            "line id",
        ),
    ),
    (
        "urgency_pressure",
        (
            "立刻",
            "馬上",
            "马上",
            "限時",
            "限时",
            "最後機會",
            "最後机会",
            "today only",
            "immediately",
            "urgent",
        ),
    ),
    (
        "guaranteed_profit",
        (
            "保證獲利",
            "保证获利",
            "穩賺不賠",
            "稳赚不赔",
            "保本",
            "高報酬",
            "guaranteed profit",
            "no risk",
        ),
    ),
]


def _clip(text: str, limit: int = 280) -> str:
    value = re.sub(r"\s+", " ", text or "").strip()
    if len(value) <= limit:
        return value
    return value[: max(1, limit - 3)] + "..."


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _guess_type(sentence: str) -> str:
    lowered = sentence.lower()
    for claim_type, words in _CLAIM_TYPE_KEYWORDS:
        if any(word.lower() in lowered for word in words):
            return claim_type
    return "statement"


def _extract_entities(sentence: str) -> list[str]:
    entities: list[str] = []
    seen: set[str] = set()
    for pattern in (_URL_RE, _MONEY_RE, _OTP_RE, _ACCOUNT_RE, _LINE_RE):
        for match in pattern.finditer(sentence):
            value = _normalize(match.group(0))
            if not value:
                continue
            lowered = value.lower()
            if lowered in seen:
                continue
            seen.add(lowered)
            entities.append(value)
            if len(entities) >= 12:
                return entities
    return entities


def _confidence(sentence: str, claim_type: str, entities: list[str]) -> float:
    score = 0.42
    if len(sentence) >= 16:
        score += 0.10
    if claim_type != "statement":
        score += 0.22
    if entities:
        score += min(0.18, 0.04 * len(entities))
    if any(token in sentence.lower() for token in ("otp", "匯款", "转账", "保證獲利", "guaranteed")):
        score += 0.06
    return max(0.30, min(0.96, round(score, 4)))


def _rule_split(text: str) -> list[str]:
    chunks: list[str] = []
    for raw in _SENTENCE_SPLIT_RE.split(text or ""):
        normalized = _normalize(raw)
        if len(normalized) < 2:
            continue
        chunks.append(normalized)
    return chunks


def _try_llm_split(text: str) -> list[str] | None:
    enabled = (os.getenv("VERIFIER_ENABLE_LLM_SPLIT", "") or "").strip().lower()
    if enabled not in {"1", "true", "yes", "on"}:
        return None

    try:
        module = importlib.import_module("app.services.llm_utils")
    except Exception:
        return None

    splitter = getattr(module, "split_claims", None)
    if not callable(splitter):
        return None

    try:
        output = splitter(text)  # type: ignore[misc]
    except Exception:
        return None

    if not isinstance(output, list):
        return None

    segments = [_normalize(str(item)) for item in output if _normalize(str(item))]
    return segments or None


def extract_claims(text: str) -> list[Claim]:
    cleaned = _normalize(text)
    if not cleaned:
        return []

    segments = _try_llm_split(cleaned) or _rule_split(cleaned)
    if not segments:
        segments = [cleaned]

    claims: list[Claim] = []
    seen: set[str] = set()
    for segment in segments:
        value = _clip(segment, limit=280)
        key = value.lower()
        if key in seen:
            continue
        seen.add(key)

        claim_type = _guess_type(value)
        entities = _extract_entities(value)
        claims.append(
            Claim(
                id=f"claim_{len(claims) + 1}",
                text=value,
                type=claim_type,
                entities=entities,
                confidence=_confidence(value, claim_type, entities),
            )
        )

        if len(claims) >= 12:
            break

    return claims
