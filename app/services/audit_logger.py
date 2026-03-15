from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.config import get_settings

_PROJECT_ROOT = Path(__file__).resolve().parents[2]


class AuditLogger:
    def __init__(self, path: str | None = None) -> None:
        settings = get_settings()
        candidate = Path(path or settings.resolved_audit_log_path)
        if not candidate.is_absolute():
            candidate = _PROJECT_ROOT / candidate
        self.path = candidate
        self._lock = threading.Lock()

    def log_event(self, event: dict[str, Any]) -> None:
        settings = get_settings()
        if not settings.resolved_feature_audit_log:
            return

        payload = dict(event or {})
        payload.setdefault("timestamp", datetime.now(timezone.utc).isoformat())

        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(payload, ensure_ascii=False) + "\n")


@lru_cache
def get_audit_logger() -> AuditLogger:
    return AuditLogger()
