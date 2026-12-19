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


# API-only CSP: no scripts/frames/objects are ever served from the API
# origin; docs (non-production) need inline assets, hence 'unsafe-inline'
# for style/script only in that surface is still denied here — Swagger UI
# is served with its own headers by FastAPI and this API CSP applies to
# API responses. HSTS is only meaningful over HTTPS; sending it always
# is safe (browsers ignore it on plain HTTP) and protects the deployed
# HTTPS origin from downgrade.
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Cache-Control": "no-store",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "Content-Security-Policy": (
        "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    ),
}


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Add security headers to every response.

    Mounted outermost (see main.py) so error responses produced by
    inner middleware — 429 rate-limit, 504 timeout, CORS preflight —
    carry the headers too.
    """

    async def dispatch(self, request: Request, call_next: Any) -> Any:
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            # Swagger/ReDoc (non-production only) load their own assets;
            # the API CSP would blank them. All other headers still apply.
            if name == "Content-Security-Policy" and request.url.path in (
                "/docs",
                "/redoc",
                "/openapi.json",
            ):
                continue
            response.headers.setdefault(name, value)
        return response
