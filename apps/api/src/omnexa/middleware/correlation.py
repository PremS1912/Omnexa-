"""Correlation ID and request logging middleware."""

import time
import uuid
from contextvars import ContextVar
from typing import Any

import structlog
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

correlation_id_ctx: ContextVar[str | None] = ContextVar("correlation_id", default=None)


def get_correlation_id() -> str:
    """Get the current correlation ID, generating one if needed."""
    cid = correlation_id_ctx.get()
    if cid is None:
        cid = str(uuid.uuid4())
        correlation_id_ctx.set(cid)
    return cid


def set_correlation_id(cid: str) -> None:
    """Set the correlation ID in the context."""
    correlation_id_ctx.set(cid)


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """Add correlation ID to requests and log context."""

    header_name = "x-request-id"

    async def dispatch(self, request: Request, call_next: Any) -> Any:
        cid = request.headers.get(self.header_name) or get_correlation_id()
        set_correlation_id(cid)

        response = await call_next(request)
        response.headers[self.header_name] = cid
        return response


class AccessLogMiddleware(BaseHTTPMiddleware):
    """Log each request with method, path, status, and duration."""

    async def dispatch(self, request: Request, call_next: Any) -> Any:
        start = time.monotonic()
        response = await call_next(request)
        duration = time.monotonic() - start

        log = structlog.get_logger().bind(
            correlation_id=correlation_id_ctx.get() or get_correlation_id(),
            method=request.method,
            path=str(request.url.path),
            status_code=response.status_code,
            duration_ms=round(duration * 1000, 2),
            user_id=getattr(request.state, "user_id", None),
            organization_id=getattr(request.state, "organization_id", None),
        )
        log.info("request")

        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Add security headers to responses."""

    async def dispatch(self, request: Request, call_next: Any) -> Any:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        return response
