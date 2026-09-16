"""Timeout middleware using ASGI timeout pattern."""

from typing import Any

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response


class TimeoutMiddleware(BaseHTTPMiddleware):
    """Basic request timeout middleware."""

    def __init__(self, app: Any, timeout: int = 30):
        super().__init__(app)
        self.timeout = timeout

    async def dispatch(self, request: Request, call_next: Any) -> Any:
        try:
            return await call_next(request)
        except TimeoutError:
            return Response(
                content=b'Request timeout',
                status_code=504,
                headers={
                    'content-type': 'application/json',
                    'x-request-id': request.headers.get('x-request-id', ''),
                },
            )
