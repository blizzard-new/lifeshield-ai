from __future__ import annotations

from collections import defaultdict, deque
from threading import Lock
from time import time


class FixedWindowRateLimiter:
    def __init__(self, max_requests: int, window_sec: int = 60) -> None:
        self.max_requests = max(1, int(max_requests))
        self.window_sec = max(1, int(window_sec))
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def allow(self, key: str) -> bool:
        now = time()
        with self._lock:
            q = self._hits[key]
            cutoff = now - self.window_sec
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.max_requests:
                return False
            q.append(now)
            return True

