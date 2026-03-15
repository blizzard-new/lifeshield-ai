"""Wikidata SPARQL/API client."""
from __future__ import annotations

import time
from typing import Any

_TIMEOUT   = 6
_RATE_WAIT = 0.4
_WD_API    = "https://www.wikidata.org/w/api.php"

_CLAIM_PROPS = {
    "P856":  "official_website",
    "P17":   "country",
    "P31":   "instance_of",
    "P452":  "industry",
    "P571":  "inception",
    "P18":   "image",
}


def _get(params: dict[str, str]) -> Any | None:
    try:
        import requests
    except ImportError:
        return None
    try:
        resp = requests.get(_WD_API, params=params, timeout=_TIMEOUT,
                            headers={"User-Agent": "LifeShieldAI/1.0"})
        if resp.status_code == 200:
            return resp.json()
    except Exception:
        pass
    return None


def _extract_claim_value(claim: dict[str, Any]) -> str:
    try:
        snak = claim.get("mainsnak", {})
        dv = snak.get("datavalue", {})
        vtype = dv.get("type", "")
        val = dv.get("value", "")
        if vtype == "string":
            return str(val)
        if vtype == "wikibase-entityid":
            return str(val.get("id", ""))
        if vtype == "time":
            return str(val.get("time", ""))[:10]
        if isinstance(val, dict):
            return str(val.get("text", val.get("id", "")))
        return str(val)
    except Exception:
        return ""


def search_entity(entity_text: str, lang: str = "zh") -> dict[str, Any]:
    """Search Wikidata for an entity and return structured information.

    Returns:
        {found, qid, label, description, aliases, claims, source}
    """
    base: dict[str, Any] = {
        "found": False, "qid": "", "label": "",
        "description": "", "aliases": [], "claims": {},
        "source": "wikidata",
    }
    target = (entity_text or "").strip()
    if not target:
        return base

    # Step 1 – wbsearchentities
    search_params: dict[str, str] = {
        "action": "wbsearchentities", "search": target,
        "language": lang, "limit": "3", "format": "json",
    }
    data = _get(search_params)
    time.sleep(_RATE_WAIT)

    if not data:
        return base
    results = data.get("search", [])
    if not results:
        return base

    best = results[0]
    qid  = str(best.get("id", ""))
    if not qid:
        return base

    base.update({
        "found":       True,
        "qid":         qid,
        "label":       best.get("label", ""),
        "description": best.get("description", ""),
        "aliases":     [a.get("value", "") for a in best.get("aliases", [])],
    })

    # Step 2 – wbgetentities for claims
    entity_params: dict[str, str] = {
        "action": "wbgetentities", "ids": qid,
        "props": "claims|labels|descriptions",
        "languages": lang, "format": "json",
    }
    entity_data = _get(entity_params)
    time.sleep(_RATE_WAIT)

    if not entity_data:
        return base

    entities = entity_data.get("entities", {})
    entity   = entities.get(qid, {})
    raw_claims = entity.get("claims", {})

    claims: dict[str, Any] = {}
    for prop_id, prop_name in _CLAIM_PROPS.items():
        if prop_id in raw_claims:
            values = []
            for claim in raw_claims[prop_id][:3]:
                v = _extract_claim_value(claim)
                if v:
                    values.append(v)
            if values:
                claims[prop_name] = values[0] if len(values) == 1 else values

    base["claims"] = claims
    return base
