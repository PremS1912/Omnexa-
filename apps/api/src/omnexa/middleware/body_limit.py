"""Body limit middleware."""

from typing import Any

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from omnexa.middleware.correlation import get_correlation_id


class BodyLimitMiddleware(BaseHTTPMiddleware):
    """Limit request body size."""

    def __init__(self, app: Any, max_body_size: int = 10 * 1024 * 1024):
        super().__init__(app)
        self.max_body_size = max_body_size

    async def dispatch(self, request: Request, call_next: Any) -> Any:
        if request.method in ('POST', 'PUT', 'PATCH'):
            content_length = request.headers.get('content-length')
            if content_length and int(content_length) > self.max_body_size:
                return JSONResponse(
                    status_code=413,
                    content={
                        'type': 'https://omnexa.invalid/problems/payload-too-large',
                        'title': 'Payload too large',
                        'status': 413,
                        'code': 'payload_too_large',
                        'detail': f'Request body exceeds maximum size of {self.max_body_size} bytes',
                        'instance': str(request.url),
                        'request_id': get_correlation_id(),
                    },
                )
        return await call_next(request)
