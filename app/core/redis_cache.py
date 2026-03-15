from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from app.core.config import get_settings


class RedisCache:
    def __init__(self) -> None:
        self._client = None
        settings = get_settings()
        if not settings.resolved_feature_redis_cache:
            return
        if not settings.resolved_redis_url:
            return
        try:
            import redis

            self._client = redis.from_url(settings.resolved_redis_url, decode_responses=True)
        except Exception:
            self._client = None

    @property
    def available(self) -> bool:
        return self._client is not None

    def get_json(self, namespace: str, key: str) -> dict[str, Any] | None:
        if self._client is None:
            return None
        cache_key = f"lifeshield:{namespace}:{key}"
        try:
            raw = self._client.get(cache_key)
            if not raw:
                return None
            payload = json.loads(raw)
            if isinstance(payload, dict):
                return payload
        except Exception:
            return None
        return None

    def set_json(self, namespace: str, key: str, value: dict[str, Any], ttl_sec: int) -> None:
        if self._client is None:
            return
        cache_key = f"lifeshield:{namespace}:{key}"
        try:
            self._client.setex(cache_key, max(1, int(ttl_sec)), json.dumps(value, ensure_ascii=False))
        except Exception:
            return


@lru_cache
def get_redis_cache() -> RedisCache:
    return RedisCache()

