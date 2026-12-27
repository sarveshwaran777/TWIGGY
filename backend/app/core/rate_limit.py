from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from typing import Tuple

from app.cache import cache_bus
from app.config import settings


class SlidingWindowRateLimiter:
    """Distributed Redis-backed window rate limiter with automatic thread-safe in-memory fallback."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._windows: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int, window_seconds: int = 60) -> Tuple[bool, int, int]:
        """Return (allowed, remaining, retry_after_seconds)."""
        if not settings.RATE_LIMIT_ENABLED:
            return (True, limit, 0)

        if settings.REDIS_URL:
            slot = int(time.time() // max(1, window_seconds))
            redis_key = f"rl:{key}:{slot}"
            count = cache_bus.incr_window_sync(redis_key, window_seconds)
            if count is not None:
                if count > limit:
                    retry_after = max(1, window_seconds - int(time.time()) % max(1, window_seconds))
                    return (False, 0, retry_after)
                return (True, max(0, limit - count), 0)

        cache_bus.record_rate_limit_fallback()
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            q = self._windows[key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= limit:
                retry_after = max(1, int(window_seconds - (now - q[0])))
                return (False, 0, retry_after)
            q.append(now)
            remaining = max(0, limit - len(q))
            return (True, remaining, 0)

    def reset(self) -> None:
        with self._lock:
            self._windows.clear()


rate_limiter = SlidingWindowRateLimiter()
