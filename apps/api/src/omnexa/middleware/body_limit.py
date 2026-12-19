"""Request body-size limit middleware (Phase 2).

Pure ASGI (not ``BaseHTTPMiddleware``) so the limit is enforced on the
actual bytes received, not only on a client-supplied ``Content-Length``
header: a chunked-encoded (or lying-header) upload is counted as it
arrives and rejected with 413 as soon as it exceeds the limit, before
the application ever sees it. Bodies within the limit are buffered
(at most ``max_body_size`` bytes, 10 MiB by default) and replayed to
the application unchanged.
"""

from __future__ import annotations

import json

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from omnexa.middleware.correlation import get_correlation_id

_BODY_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


class BodyLimitMiddleware:
    """Reject request bodies larger than ``max_body_size`` bytes."""

    def __init__(self, app: ASGIApp, max_body_size: int = 10 * 1024 * 1024) -> None:
        self.app = app
        self.max_body_size = max_body_size

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("method", "GET") not in _BODY_METHODS:
            await self.app(scope, receive, send)
            return

        headers = {name.decode("latin-1").lower(): value for name, value in scope["headers"]}
        declared = headers.get("content-length")
        if declared is not None:
            try:
                declared_size = int(declared)
            except ValueError:
                declared_size = -1
            if declared_size > self.max_body_size:
                await self._reject(send)
                return
            # An unparseable Content-Length falls through to byte
            # counting below rather than being trusted or crashing.

        chunks: list[bytes] = []
        total = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                # Client went away mid-body; hand the disconnect to the
                # app so it can abandon the request.
                async def disconnected() -> Message:
                    return {"type": "http.disconnect"}

                await self.app(scope, disconnected, send)
                return
            if message["type"] != "http.request":
                continue
            chunk = message.get("body", b"")
            total += len(chunk)
            if total > self.max_body_size:
                await self._reject(send)
                return
            chunks.append(chunk)
            if not message.get("more_body", False):
                break

        body = b"".join(chunks)
        replayed = False

        async def replay() -> Message:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": body, "more_body": False}
            # After the buffered body, defer to the real channel (e.g.
            # disconnect notifications while a response streams).
            return await receive()

        await self.app(scope, replay, send)

    async def _reject(self, send: Send) -> None:
        payload = json.dumps(
            {
                "type": "https://omnexa.invalid/problems/payload-too-large",
                "title": "Payload too large",
                "status": 413,
                "code": "payload_too_large",
                "detail": f"Request body exceeds maximum size of {self.max_body_size} bytes",
                "request_id": get_correlation_id(),
            }
        ).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/problem+json"),
                    (b"content-length", str(len(payload)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": payload})
