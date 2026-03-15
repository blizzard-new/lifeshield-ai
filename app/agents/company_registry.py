import json
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STUB_FILE = ROOT / "data" / "company_stub.json"


def _normalize_name(name: str) -> str:
    return "".join((name or "").strip().lower().split())


@lru_cache(maxsize=1)
def _load_stub_rows() -> list[dict[str, str]]:
    if not STUB_FILE.exists():
        return []
    try:
        data = json.loads(STUB_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    rows: list[dict[str, str]] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        rows.append(
            {
                "company_name": str(item.get("company_name", "")).strip(),
                "info": str(item.get("info", "")).strip(),
            }
        )
    return rows


def lookup_company(company_name: str) -> dict[str, object]:
    target = (company_name or "").strip()
    base = {
        "registered": False,
        "company_name": target,
        "info": "",
        "evidence_text": "",
    }
    if not target:
        return base

    rows = _load_stub_rows()
    if not rows:
        base["evidence_text"] = "Company registry: local stub data unavailable."
        return base

    target_norm = _normalize_name(target)
    best: dict[str, str] | None = None
    for row in rows:
        name = row.get("company_name", "")
        name_norm = _normalize_name(name)
        if not name_norm:
            continue
        if name_norm == target_norm:
            best = row
            break
        if target_norm in name_norm or name_norm in target_norm:
            best = row

    if best is None:
        base["evidence_text"] = f"Company registry: no local stub record for `{target}`."
        return base

    base["registered"] = True
    base["company_name"] = best.get("company_name", target)
    base["info"] = best.get("info", "")
    base["evidence_text"] = f"Company registry: local stub matched `{base['company_name']}`."
    return base
