"""Thread-safe / PostgreSQL-backed sliding-window rate limiter and proxy-aware client IP helper."""

from __future__ import annotations

import logging
import time
from collections import deque
from threading import Lock

from fastapi import Request
from psycopg.rows import dict_row

from ireceptionist.integrations.pg_pool import pg_connection

logger = logging.getLogger(__name__)


class SlidingWindowRateLimiter:
    """Per-key rate limiter backed by PostgreSQL when configured, with in-memory fallback."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = {}
        self._lock = Lock()

    def check(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int = 60,
        database_url: str = "",
    ) -> tuple[bool, int]:
        if limit <= 0:
            return True, 0
        if database_url:
            try:
                return self._check_postgres(
                    key,
                    limit=limit,
                    window_seconds=window_seconds,
                    database_url=database_url,
                )
            except Exception:
                logger.warning(
                    "PostgreSQL rate limit check failed for %s; falling back to local memory",
                    key,
                    exc_info=True,
                )
        return self._check_memory(key, limit=limit, window_seconds=window_seconds)

    def _check_postgres(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
        database_url: str,
    ) -> tuple[bool, int]:
        with (
            pg_connection(database_url, row_factory=dict_row, tenant_id="*") as conn,
            conn.cursor() as cur,
        ):
            cur.execute(
                """
                INSERT INTO rate_limit_buckets (bucket_key, window_start, hit_count)
                VALUES (%s, NOW(), 1)
                ON CONFLICT (bucket_key) DO UPDATE SET
                    window_start = CASE
                        WHEN rate_limit_buckets.window_start + (%s * INTERVAL '1 second') <= NOW()
                            THEN NOW()
                        ELSE rate_limit_buckets.window_start
                    END,
                    hit_count = CASE
                        WHEN rate_limit_buckets.window_start + (%s * INTERVAL '1 second') <= NOW()
                            THEN 1
                        ELSE rate_limit_buckets.hit_count + 1
                    END
                RETURNING
                    hit_count,
                    GREATEST(
                        1,
                        CEIL(EXTRACT(EPOCH FROM ((window_start + (%s * INTERVAL '1 second')) - NOW())))
                    )::INTEGER AS retry_after
                """,
                (key, window_seconds, window_seconds, window_seconds),
            )
            row = cur.fetchone()
            conn.commit()
        if not row:
            return True, 0
        hit_count = int(row["hit_count"])
        retry_after = max(1, int(row["retry_after"] or 1))
        if hit_count > limit:
            return False, retry_after
        return True, 0

    def _check_memory(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
    ) -> tuple[bool, int]:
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
    """Extract client IP, reading the rightmost X-Forwarded-For hop behind a trusted proxy."""
    if trust_proxy_headers:
        raw_xff = request.headers.get("X-Forwarded-For", "")
        hops = [h.strip() for h in raw_xff.split(",") if h.strip()]
        if hops:
            return hops[-1]
    return request.client.host if request.client else "unknown"
