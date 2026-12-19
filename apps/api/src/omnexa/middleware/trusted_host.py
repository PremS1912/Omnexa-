"""Trusted-host (Host header) validation with health-check exemption."""

from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

# Liveness/readiness probes must answer no matter which Host the platform
# health checker sends (Render, load balancers, and container probes often
# use an internal hostname or IP). They expose no user data, so exempting
# exactly these paths does not weaken host validation for the API itself.
HEALTH_CHECK_PATHS = frozenset({"/healthz", "/readyz"})


class HealthExemptTrustedHostMiddleware(TrustedHostMiddleware):
    """Starlette TrustedHostMiddleware, except health checks always pass.

    ``allowed_hosts`` comes from ``Settings.trusted_hosts`` (TRUSTED_HOSTS):
    exact hostnames, or ``*.example.com`` for subdomains. An empty list
    rejects every non-health request, which is how production fails closed
    when TRUSTED_HOSTS has not been configured.
    """

    def __init__(self, app: ASGIApp, allowed_hosts: list[str] | None = None) -> None:
        super().__init__(app, allowed_hosts=allowed_hosts)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket") and scope.get("path") in HEALTH_CHECK_PATHS:
            await self.app(scope, receive, send)
            return
        # Hostnames are case-insensitive, but Starlette compares the Host
        # header verbatim against the (lowercased) allowlist. Normalize a
        # copy of the scope so "OMNEXA-API.ONRENDER.COM" still matches.
        headers = scope.get("headers")
        if headers:
            lowered = [
                (name, value.lower() if name == b"host" else value) for name, value in headers
            ]
            if lowered != headers:
                scope = {**scope, "headers": lowered}
        await super().__call__(scope, receive, send)
