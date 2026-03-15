from __future__ import annotations

import importlib
from typing import Any


def profiler_llm_reason(
    *,
    text: str,
    context: dict[str, Any],
    enabled: bool,
) -> str | None:
    if not enabled:
        return None

    try:
        module = importlib.import_module("app.services.llm_utils")
    except Exception:
        return None

    llm_fn = getattr(module, "profiler_llm_reason", None)
    if not callable(llm_fn):
        llm_fn = getattr(module, "analyze_profiler", None)
    if not callable(llm_fn):
        return None

    try:
        output = llm_fn(text=text, context=context)  # type: ignore[misc]
    except TypeError:
        try:
            output = llm_fn(text, context)  # type: ignore[misc]
        except Exception:
            return None
    except Exception:
        return None

    if isinstance(output, str):
        value = output.strip()
        return value or None
    if isinstance(output, dict):
        for key in ("analysis", "reasoning", "summary", "text"):
            value = str(output.get(key, "")).strip()
            if value:
                return value
    return None
