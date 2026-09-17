"""Rate limit scaffold middleware."""

import time
from collections import defaultdict
from typing import Any

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Basic in-memory rate limit scaffold."""

    def __init__(self, app: Any, max_requests: int = 100, window_seconds: int = 60):
        super().__init__(app)
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[tuple[str, str], tuple[int, float]] = defaultdict(
            lambda: (0, time.monotonic())
        )

    def reset(self) -> None:
        """Clear in-memory counters. Intended for isolated test runs."""
        self._buckets.clear()

    async def dispatch(self, request: Request, call_next: Any) -> Any:
        client_ip = request.client.host if request.client else 'unknown'
        key = (client_ip, request.url.path)

        count, window_start = self._buckets[key]
        now = time.monotonic()

        if now - window_start > self.window_seconds:
            count = 0
            window_start = now

        count += 1
        self._buckets[key] = (count, window_start)

        if count > self.max_requests:
            return JSONResponse(
                status_code=429,
                content={
                    'type': 'https://omnexa.invalid/problems/rate-limited',
                    'title': 'Rate limit exceeded',
                    'status': 429,
                    'code': 'rate_limited',
                    'detail': f'Rate limit exceeded: {self.max_requests} requests per {self.window_seconds}s',
                    'instance': str(request.url),
                },
            )

        return await call_next(request)
