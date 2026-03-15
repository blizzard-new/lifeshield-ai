import re
from typing import Any

from app.agents.url_utils import extract_domains, extract_urls

PHONE_TW_MOBILE_RE = re.compile(r"(?:\+?886[-\s]?)?0?9\d{2}[-\s]?\d{3}[-\s]?\d{3}")
PHONE_TW_LANDLINE_RE = re.compile(r"(?:\+?886[-\s]?)?0\d[-\s]?\d{7,8}")
MONEY_RE = re.compile(
    r"(?:NT\$|TWD|USD|\$)\s?\d[\d,]*(?:\.\d+)?|\d[\d,]*(?:\.\d+)?\s*(?:\u5143|\u584a|\u842c|\u5343|\u5104)",
    re.IGNORECASE,
)
TIME_RE = re.compile(
    r"\b\d{1,2}:\d{2}\b|\b\d{4}[/-]\d{1,2}[/-]\d{1,2}\b|\b\d{1,2}/\d{1,2}\b|"
    r"(?:\u4eca\u5929|\u660e\u5929|\u5f8c\u5929|\u4eca\u665a|\u7acb\u5373|\u99ac\u4e0a|\u665a\u4e0a|\u4e0b\u5348)\d{0,2}(?:\u9ede|\u65f6|\u6642)?",
    re.IGNORECASE,
)
BANK_ACCOUNT_RE = re.compile(r"\b\d{10,16}\b|\b\d{3,5}-\d{4,8}-\d{3,5}\b")
LINE_ID_LABEL_RE = re.compile(r"(?:line[\s_-]*id)\s*[:\uff1a]?\s*([a-zA-Z0-9._-]{3,})", re.IGNORECASE)
LINE_ID_AT_RE = re.compile(r"(?<!\w)@([a-zA-Z0-9._-]{4,})(?!\w)")
COMPANY_RE = re.compile(
    r"[\u4e00-\u9fffA-Za-z0-9]{2,30}(?:\u6709\u9650\u516c\u53f8|\u80a1\u4efd\u6709\u9650\u516c\u53f8|\u516c\u53f8|\u9280\u884c|\u8b49\u5238)"
)
PERSON_WITH_TITLE_RE = re.compile(r"(?:\u8001\u5e2b|\u7d93\u7406|\u4e3b\u4efb|\u9867\u554f|\u5148\u751f|\u5c0f\u59d0|\u535a\u58eb)\s*([\u4e00-\u9fff]{2,4})")
COMMON_SURNAMES = set(
    "\u9673\u6797\u9ec3\u5f35\u674e\u738b\u5433\u5289\u8521\u694a\u8a31\u912d\u8b1d\u90ed\u6d2a\u9084\u66fe\u5ed6\u8cf4\u5468\u5f90"
    "\u8607\u8449\u838a\u5442\u6c5f\u4f55\u856d\u7f85\u9ad8\u6f58\u7c21\u6731\u937e\u6e38\u5f6d\u8a79\u80e1\u65bd\u6c88\u4f59\u76e7"
)
PERSON_STOP_WORDS = {"\u5e36\u55ae", "\u4fdd\u8b49", "\u7372\u5229", "\u6295\u8cc7", "\u8f49\u5e33", "\u5ba2\u670d"}


def _unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    output: list[str] = []
    for raw in values:
        value = (raw or "").strip()
        if not value or value in seen:
            continue
        seen.add(value)
        output.append(value)
    return output


def _is_likely_person_name(token: str) -> bool:
    value = (token or "").strip()
    if len(value) < 2 or len(value) > 4:
        return False
    if not re.fullmatch(r"[\u4e00-\u9fff]{2,4}", value):
        return False
    if value[0] not in COMMON_SURNAMES:
        return False
    return not any(stop in value for stop in PERSON_STOP_WORDS)


def extract_entities(text: str) -> dict[str, Any]:
    content = text or ""
    phone_tw = _unique(PHONE_TW_MOBILE_RE.findall(content) + PHONE_TW_LANDLINE_RE.findall(content))
    urls = _unique(extract_urls(content))
    domains = _unique(extract_domains(content))
    money = _unique(MONEY_RE.findall(content))
    time_items = _unique(TIME_RE.findall(content))
    bank_accounts = _unique(BANK_ACCOUNT_RE.findall(content))
    line_ids = _unique(LINE_ID_LABEL_RE.findall(content) + LINE_ID_AT_RE.findall(content))
    company_like = _unique(COMPANY_RE.findall(content))

    person_candidates = _unique(PERSON_WITH_TITLE_RE.findall(content))
    person_like = [name for name in person_candidates if _is_likely_person_name(name)]

    entities = {
        "phone_tw": phone_tw,
        "url": urls,
        "domain": domains,
        "money": money,
        "time": time_items,
        "bank_account_like": bank_accounts,
        "line_id_like": line_ids,
        "company_like": company_like,
        "person_like": person_like,
    }

    hit_parts = [f"{kind}({len(items)})" for kind, items in entities.items() if items]
    evidence_text = "Entities: " + ", ".join(hit_parts) if hit_parts else "Entities: no high-signal entities."

    return {
        "entities": entities,
        "evidence_text": evidence_text,
    }
