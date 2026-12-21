"""Rate limit middleware: tiered, normalized-path, bounded buckets.

In-memory per process (documented limitation: limits are per instance).
Keys use a normalized path template — UUIDs and long numeric ids are
collapsed — so rotating resource ids cannot bypass a limit. Buckets
are evicted when expired and the table is hard-capped. Login, AI and
upload paths get stricter tiers than the general limit.
"""

import re
import time
from typing import Any

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

_UUID_RE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
_NUMERIC_SEGMENT_RE = re.compile(r"/\d{4,}(?=/|$)")
_MAX_BUCKETS = 10_000


def normalize_path(path: str) -> str:
    """Collapse per-resource ids so one limit covers a route template."""
    normalized = _UUID_RE.sub("{id}", path)
    return _NUMERIC_SEGMENT_RE.sub("/{id}", normalized)


def tier_for_path(path: str, default_limit: int) -> tuple[str, int]:
    """(tier name, requests-per-window) for a normalized path."""
    if path.endswith(
        (
            "/auth/login",
            "/auth/register",
            "/auth/refresh",
            "/auth/forgot-password",
            "/auth/reset-password",
        )
    ):
        return "auth", min(default_limit, 20)
    if "/ai/" in path or path.endswith(("/chat", "/chat/stream")) or "/agents" in path:
        return "ai", min(default_limit, 30)
    if "/files" in path or path.endswith("/upload"):
        return "upload", min(default_limit, 30)
    return "general", default_limit


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Fixed-window in-memory rate limiter with tiered limits."""

    def __init__(self, app: Any, max_requests: int = 100, window_seconds: int = 60):
        super().__init__(app)
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[tuple[str, str, str], tuple[int, float]] = {}

    def reset(self) -> None:
        """Clear in-memory counters. Intended for isolated test runs."""
        self._buckets.clear()

    def _evict(self, now: float) -> None:
        expired = [
            key
            for key, (_count, start) in self._buckets.items()
            if now - start > self.window_seconds
        ]
        for key in expired:
            del self._buckets[key]
        # Hard cap: drop oldest buckets first if still oversized.
        while len(self._buckets) > _MAX_BUCKETS:
            oldest = min(self._buckets, key=lambda k: self._buckets[k][1])
            del self._buckets[oldest]

    async def dispatch(self, request: Request, call_next: Any) -> Any:
        client_ip = request.client.host if request.client else "unknown"
        normalized = normalize_path(request.url.path)
        tier, limit = tier_for_path(normalized, self.max_requests)
        key = (client_ip, tier, normalized)
        now = time.monotonic()
        if len(self._buckets) > _MAX_BUCKETS or key not in self._buckets:
            self._evict(now)

        count, window_start = self._buckets.get(key, (0, now))
        if now - window_start > self.window_seconds:
            count = 0
            window_start = now
        count += 1
        self._buckets[key] = (count, window_start)

        if count > limit:
            retry_after = max(int(self.window_seconds - (now - window_start)), 1)
            return JSONResponse(
                status_code=429,
                headers={"Retry-After": str(retry_after)},
                content={
                    "type": "https://omnexa.invalid/problems/rate-limited",
                    "title": "Rate limit exceeded",
                    "status": 429,
                    "code": "rate_limited",
                    "detail": f"Rate limit exceeded: {limit} requests per {self.window_seconds}s",
                    "instance": normalized,
                },
            )

        return await call_next(request)
