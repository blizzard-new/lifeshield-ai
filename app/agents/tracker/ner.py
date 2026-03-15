"""NER module for TrackerAgent.

Priority: spaCy (zh_core_web_sm → en_core_web_sm) → regex fallback.
"""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

from app.agents.tracker.schemas import Entity

# ── Regex patterns (fallback) ────────────────────────────────────────────────
_URL_RE      = re.compile(r"https?://[^\s]+|www\.[^\s]+", re.I)
_EMAIL_RE    = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
_PHONE_RE    = re.compile(r"(?:\+?886[-\s]?)?0?9\d{2}[-\s]?\d{3}[-\s]?\d{3}|(?:\+?886[-\s]?)?0\d[-\s]?\d{7,8}")
_COMPANY_RE  = re.compile(
    r"[\u4e00-\u9fffA-Za-z0-9]{2,30}"
    r"(?:股份有限公司|有限公司|有限責任公司|公司|集團|銀行|證券|Inc\.?|Ltd\.?|Co\.?|Corp\.?|LLC)"
)
_PERSON_RE   = re.compile(
    r"(?:老師|經理|主任|顧問|先生|小姐|博士|執行長|總經理)\s*([\u4e00-\u9fff]{2,4})"
)
_MONEY_RE    = re.compile(
    r"(?:NT\$|TWD|USD|\$)\s?\d[\d,]*(?:\.\d+)?|\d[\d,]*\s*(?:元|塊|萬|千|億)",
    re.I,
)

_SEEN_KEY = lambda e: (e.type, e.text)  # noqa: E731


@lru_cache(maxsize=1)
def _load_spacy() -> Any | None:
    from app.core.config import get_settings
    settings = get_settings()
    model_name = settings.resolved_spacy_model
    candidates = [model_name, "zh_core_web_sm", "en_core_web_sm"]
    for name in candidates:
        try:
            import spacy  # type: ignore
            return spacy.load(name)
        except Exception:
            continue
    return None


def _regex_extract(text: str) -> list[Entity]:
    entities: list[Entity] = []
    seen: set[tuple[str, str]] = set()

    def _add(etype: str, raw: str, norm: str | None = None, conf: float = 0.8) -> None:
        t = raw.strip()
        n = (norm or t).strip()
        key = (etype, t)
        if t and key not in seen:
            seen.add(key)
            entities.append(Entity(type=etype, text=t, normalized=n, confidence=conf))

    for m in _URL_RE.finditer(text):
        _add("URL", m.group(), conf=0.95)
    for m in _EMAIL_RE.finditer(text):
        _add("EMAIL", m.group(), conf=0.95)
    for m in _PHONE_RE.finditer(text):
        _add("PHONE", m.group(), conf=0.85)
    for m in _COMPANY_RE.finditer(text):
        _add("COMPANY", m.group(), conf=0.75)
    for m in _PERSON_RE.finditer(text):
        _add("PERSON", m.group(1), conf=0.65)
    for m in _MONEY_RE.finditer(text):
        _add("MONEY", m.group(), conf=0.80)

    return entities


def extract_entities(text: str) -> list[Entity]:
    """Extract named entities. Uses spaCy when available, regex otherwise."""
    raw = (text or "").strip()
    if not raw:
        return []

    # Always run regex to catch URLs / emails / phones spaCy may miss
    regex_entities = _regex_extract(raw)
    seen: set[tuple[str, str]] = {_SEEN_KEY(e) for e in regex_entities}

    nlp = _load_spacy()
    if nlp is None:
        return regex_entities

    try:
        doc = nlp(raw[:10000])  # cap to avoid OOM on huge inputs
        spacy_map = {"PERSON": "PERSON", "ORG": "ORG", "GPE": "GPE",
                     "LOC": "LOC", "PRODUCT": "PRODUCT", "EVENT": "EVENT",
                     "MONEY": "MONEY", "DATE": "DATE"}
        for ent in doc.ents:
            etype = spacy_map.get(ent.label_, ent.label_)
            key = (etype, ent.text.strip())
            if key not in seen and ent.text.strip():
                seen.add(key)
                regex_entities.append(Entity(
                    type=etype,
                    text=ent.text.strip(),
                    normalized=ent.text.strip(),
                    confidence=0.85,
                ))
    except Exception:
        pass  # spaCy failed mid-way; return what we have

    return regex_entities
