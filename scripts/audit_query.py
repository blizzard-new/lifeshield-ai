from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import get_settings


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _load_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        content = line.strip()
        if not content:
            continue
        try:
            obj = json.loads(content)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            rows.append(obj)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Query audit trail records")
    parser.add_argument("--event-id", dest="event_id", default="", help="Exact event_id match")
    parser.add_argument("--date-from", dest="date_from", default="", help="ISO datetime inclusive")
    parser.add_argument("--date-to", dest="date_to", default="", help="ISO datetime inclusive")
    parser.add_argument("--limit", dest="limit", type=int, default=20, help="Max rows to print")
    args = parser.parse_args()

    settings = get_settings()
    path = Path(settings.resolved_audit_log_path)
    if not path.is_absolute():
        path = ROOT / path
    rows = _load_rows(path)

    event_id_filter = (args.event_id or "").strip()
    dt_from = _parse_iso(args.date_from)
    dt_to = _parse_iso(args.date_to)
    limit = max(1, int(args.limit))

    filtered: list[dict[str, Any]] = []
    for row in rows:
        event_id = str(row.get("event_id", "")).strip()
        timestamp = str(row.get("timestamp", "")).strip()
        dt_value = _parse_iso(timestamp)

        if event_id_filter and event_id != event_id_filter:
            continue
        if dt_from is not None and (dt_value is None or dt_value < dt_from):
            continue
        if dt_to is not None and (dt_value is None or dt_value > dt_to):
            continue
        filtered.append(row)

    filtered = sorted(filtered, key=lambda item: str(item.get("timestamp", "")), reverse=True)
    selected = filtered[:limit]

    print(f"audit_path={path}")
    print(f"matched={len(filtered)} showing={len(selected)}")
    for row in selected:
        print(
            json.dumps(
                {
                    "event_id": row.get("event_id"),
                    "timestamp": row.get("timestamp"),
                    "input_type": row.get("input_type"),
                    "risk_label": row.get("risk_label"),
                    "risk_level": row.get("risk_level"),
                    "confidence_raw": row.get("confidence_raw"),
                    "confidence_calibrated": row.get("confidence_calibrated"),
                    "duration_ms": row.get("duration_ms"),
                    "key_signals_summary": row.get("key_signals_summary"),
                    "errors": row.get("errors", []),
                },
                ensure_ascii=False,
            )
        )


if __name__ == "__main__":
    main()
