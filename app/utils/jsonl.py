from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parents[2]


def read_jsonl(path: str | Path, limit: int | None = None, newest_first: bool = True) -> list[dict[str, Any]]:
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = _PROJECT_ROOT / candidate

    if not candidate.exists():
        return []

    rows: list[dict[str, Any]] = []
    try:
        with candidate.open("r", encoding="utf-8") as fh:
            for line in fh:
                content = line.strip()
                if not content:
                    continue
                try:
                    payload = json.loads(content)
                except json.JSONDecodeError:
                    continue
                if isinstance(payload, dict):
                    rows.append(payload)
    except Exception:
        return []

    if newest_first:
        rows.reverse()

    if limit is not None and limit > 0:
        return rows[:limit]
    return rows

