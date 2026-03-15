from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.agents.verifier.schemas import DecisionLogEntry


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def append_log(
    decision_log: list[DecisionLogEntry] | None,
    *,
    stage: str,
    event: str,
    message: str = "",
    source: str | None = None,
    level: str = "info",
    detail: dict[str, Any] | None = None,
) -> None:
    if decision_log is None:
        return

    decision_log.append(
        DecisionLogEntry(
            step=len(decision_log) + 1,
            stage=stage,
            event=event,
            source=source,
            level=level,
            timestamp=now_iso(),
            message=message,
            detail=detail or {},
        )
    )
