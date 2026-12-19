"""Auth middleware — access-token identification (Phase 2).

Pure ASGI. When a valid Bearer access token is present, its subject
and organization are placed on ``request.state`` (``user_id`` /
``organization_id``) for logging, metrics and handlers that want the
caller identity without re-decoding the token.

This middleware deliberately never rejects a request: public routes
(health, register, login) must stay reachable, and authorization is
enforced per-route by the auth dependencies
(``domains/auth/deps.py``), which re-validate the token and check
organization membership against the database. An invalid/expired
token therefore results in anonymous state here and a 401 from the
route dependency, never in trusted state.
"""

from __future__ import annotations

import logging

from starlette.types import ASGIApp, Receive, Scope, Send

# Stdlib logger: core.logging imports middleware.correlation, so importing
# it here would close a cycle through the middleware package __init__.
logger = logging.getLogger("auth.middleware")


class AuthMiddleware:
    """Validate access tokens (if present) and set request state."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            user_id: str | None = None
            organization_id: str | None = None
            headers = {
                name.decode("latin-1").lower(): value.decode("latin-1")
                for name, value in scope.get("headers", [])
            }
            auth_header = headers.get("authorization", "")
            if auth_header.startswith("Bearer "):
                token = auth_header[7:].strip()
                if token:
                    try:
                        from omnexa.domains.auth.service import decode_access_token

                        payload = decode_access_token(token)
                        sub = payload.get("sub")
                        org = payload.get("org")
                        user_id = str(sub) if sub else None
                        organization_id = str(org) if org else None
                    except Exception:
                        logger.info("auth.invalid_token path=%s", scope.get("path", ""))
            state = scope.setdefault("state", {})
            state["user_id"] = user_id
            state["organization_id"] = organization_id
        await self.app(scope, receive, send)
