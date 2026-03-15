"""Taiwan MOEA company registry lookup.

Primary: GCIS Open Data JSON API
Fallback: empty list (never crash)
"""
from __future__ import annotations

import re
import time
from functools import lru_cache
from typing import Any

from app.core.config import get_settings
from app.agents.tracker.schemas import CompanyRecord

_TIMEOUT    = 8
_RATE_WAIT  = 0.5

# GCIS Open Data API endpoints
_API_BY_NAME   = "https://data.gcis.nat.gov.tw/od/data/api/236EE382-4942-41A9-BD03-CA0709025E7C"
_API_BY_TAXID  = "https://data.gcis.nat.gov.tw/od/data/api/6BBA2268-1367-4B42-9CCA-BC17499EBE8F"
_TAX_RE        = re.compile(r"^\d{8}$")


def _safe_get(url: str, params: dict[str, str]) -> list[dict[str, Any]]:
    try:
        import requests
    except ImportError:
        return []
    try:
        resp = requests.get(
            url, params=params, timeout=_TIMEOUT,
            headers={"User-Agent": "LifeShieldAI/1.0"},
        )
        if resp.status_code != 200:
            return []
        data = resp.json()
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _parse_record(raw: dict[str, Any]) -> CompanyRecord:
    return CompanyRecord(
        name=str(raw.get("Company_Name", raw.get("Business_Name", ""))).strip(),
        tax_id=str(raw.get("Business_Accounting_NO", "")).strip() or None,
        status=str(raw.get("Company_Status_Desc", raw.get("Business_Status_Desc", ""))).strip() or None,
        representative=str(raw.get("Responsible_Name", "")).strip() or None,
        address=str(raw.get("Company_Location", raw.get("Business_Address", ""))).strip() or None,
        source_url="https://gcis.nat.gov.tw/",
        confidence=0.85,
    )


def lookup_company(name_or_taxid: str) -> list[CompanyRecord]:
    """Query MOEA GCIS open data.

    Accepts company name or 8-digit tax ID. Falls back to empty list on error.
    """
    settings = get_settings()

    target = (name_or_taxid or "").strip()
    if not target:
        return []

    if settings.resolved_moea_mode == "stub":
        return []

    records: list[CompanyRecord] = []

    if _TAX_RE.match(target):
        # Query by tax ID
        rows = _safe_get(_API_BY_TAXID, {
            "$format": "json",
            "$filter": f"Business_Accounting_NO eq '{target}'",
            "$top": "5",
        })
        time.sleep(_RATE_WAIT)
        for row in rows:
            records.append(_parse_record(row))
    else:
        # Query by company name (contains)
        rows = _safe_get(_API_BY_NAME, {
            "$format": "json",
            "$filter": f"Company_Name like '{target}'",
            "$top": "5",
        })
        time.sleep(_RATE_WAIT)
        for row in rows:
            records.append(_parse_record(row))

    deduped: list[CompanyRecord] = []
    seen: set[tuple[str, str]] = set()
    for record in records:
        key = ((record.name or "").strip(), (record.tax_id or "").strip())
        if key in seen:
            continue
        seen.add(key)
        deduped.append(record)

    return deduped
