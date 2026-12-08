"""Thread-safe sliding-window rate limiter and proxy-aware client IP helper."""

from __future__ import annotations

import time
from collections import deque
from threading import Lock

from fastapi import Request


class SlidingWindowRateLimiter:
    """Thread-safe per-key sliding-window rate limiter."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = {}
        self._lock = Lock()

    def check(self, key: str, *, limit: int, window_seconds: int = 60) -> tuple[bool, int]:
        if limit <= 0:
            return True, 0
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            q = self._hits.setdefault(key, deque())
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= limit:
                retry_after = max(1, int(q[0] + window_seconds - now))
                return False, retry_after
            q.append(now)
            return True, 0


shared_rate_limiter = SlidingWindowRateLimiter()


def get_client_ip(request: Request, *, trust_proxy_headers: bool = False) -> str:
    """Extract client IP, reading X-Forwarded-For only when behind a trusted proxy."""
    if trust_proxy_headers:
        xff = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
        if xff:
            return xff
    return request.client.host if request.client else "unknown"
