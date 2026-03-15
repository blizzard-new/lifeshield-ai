from __future__ import annotations

import json
import logging
from functools import lru_cache
from typing import Any


@lru_cache
def get_structured_logger() -> logging.Logger:
    logger = logging.getLogger("lifeshield.structured")
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.propagate = False
    return logger


def log_event(event: str, **payload: Any) -> None:
    logger = get_structured_logger()
    body = {"event": event, **payload}
    try:
        logger.info(json.dumps(body, ensure_ascii=False))
    except Exception:
        logger.info(str(body))

