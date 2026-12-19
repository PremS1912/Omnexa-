"""Request timeout middleware (Phase 2).

Pure ASGI: the downstream app runs under ``asyncio.wait_for`` so a hung
handler is actually cancelled (the previous scaffold only translated a
``TimeoutError`` somebody else raised, and was never mounted). If the
deadline passes before the response has started, the client gets a
504 problem response; if the response already started (streaming),
the connection is aborted by cancellation instead of a second,
invalid response being attempted.

Exempt: health probes (a slow dependency must not make liveness flap)
and SSE streaming paths (long-lived by design; the stream handler
owns its own provider timeouts). ``timeout_seconds <= 0`` disables.
"""

from __future__ import annotations

import asyncio
import json
import logging

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from omnexa.middleware.correlation import get_correlation_id

# Stdlib logger: see middleware/auth.py (import-cycle avoidance).
logger = logging.getLogger("timeout.middleware")

_EXEMPT_PATHS = frozenset({"/healthz", "/readyz"})
_EXEMPT_SUFFIXES = ("/chat/stream",)


class TimeoutMiddleware:
    """Cancel requests that exceed ``timeout_seconds`` with a 504."""

    def __init__(self, app: ASGIApp, timeout_seconds: float = 300.0) -> None:
        self.app = app
        self.timeout_seconds = timeout_seconds
        # Backwards-compatible attribute name from the scaffold.
        self.timeout = timeout_seconds

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = str(scope.get("path", ""))
        if (
            scope["type"] != "http"
            or self.timeout_seconds <= 0
            or path in _EXEMPT_PATHS
            or path.endswith(_EXEMPT_SUFFIXES)
        ):
            await self.app(scope, receive, send)
            return

        response_started = False

        async def tracking_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await asyncio.wait_for(
                self.app(scope, receive, tracking_send),
                timeout=self.timeout_seconds,
            )
        except TimeoutError:
            logger.warning(
                "request.timeout path=%s timeout_seconds=%s response_started=%s",
                path,
                self.timeout_seconds,
                response_started,
            )
            if response_started:
                # Headers/body already sent; nothing valid left to send.
                raise
            payload = json.dumps(
                {
                    "type": "https://omnexa.invalid/problems/gateway-timeout",
                    "title": "Request timeout",
                    "status": 504,
                    "code": "request_timeout",
                    "detail": f"Request exceeded {self.timeout_seconds:g} seconds",
                    "request_id": get_correlation_id(),
                }
            ).encode()
            await send(
                {
                    "type": "http.response.start",
                    "status": 504,
                    "headers": [
                        (b"content-type", b"application/problem+json"),
                        (b"content-length", str(len(payload)).encode()),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": payload})
