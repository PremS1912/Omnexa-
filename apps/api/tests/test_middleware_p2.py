"""Phase 2 middleware: auth identification, request timeout, body limit.

Regression coverage for the audit finding that AuthMiddleware and
TimeoutMiddleware were defined but never mounted, and that the body
limit trusted Content-Length only (chunked uploads bypassed it).
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from omnexa.core.config import Settings
from omnexa.domains.auth.service import create_access_token
from omnexa.main import create_app
from omnexa.middleware.auth import AuthMiddleware
from omnexa.middleware.body_limit import BodyLimitMiddleware
from omnexa.middleware.timeout import TimeoutMiddleware


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "APP_ENV": "development",
        "DATABASE_URL": "postgresql+psycopg://omnexa:changeme@127.0.0.1:5432/omnexa",
        "AUTH_ACCESS_TOKEN_SECRET": "test-secret-at-least-32-characters-long",
        "INTEGRATION_ENCRYPTION_KEY": "test-encryption-key-0123456789abcdef",
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


@asynccontextmanager
async def _client(settings: Settings) -> AsyncGenerator[AsyncClient, None]:
    app = create_app(settings)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        yield client


async def _echo_app(scope: Any, receive: Any, send: Any) -> None:
    body = b""
    while True:
        message = await receive()
        if message["type"] == "http.request":
            body += message.get("body", b"")
            if not message.get("more_body", False):
                break
    payload = json.dumps({"received": len(body), "state": scope.get("state", {})}).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 200,
            "headers": [(b"content-type", b"application/json")],
        }
    )
    await send({"type": "http.response.body", "body": payload})


def _scope(path: str = "/echo", method: str = "POST", headers: list[Any] | None = None) -> dict:
    return {
        "type": "http",
        "method": method,
        "path": path,
        "headers": headers or [],
        "state": {},
    }


async def _call(app: Any, scope: dict, chunks: list[bytes]) -> tuple[int, bytes]:
    messages = [
        {"type": "http.request", "body": chunk, "more_body": i < len(chunks) - 1}
        for i, chunk in enumerate(chunks)
    ] or [{"type": "http.request", "body": b"", "more_body": False}]

    async def receive() -> dict:
        return messages.pop(0) if messages else {"type": "http.disconnect"}

    sent: list[dict] = []

    async def send(message: dict) -> None:
        sent.append(message)

    await app(scope, receive, send)
    status = next(m["status"] for m in sent if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return status, body


class TestBodyLimit:
    @pytest.mark.asyncio
    async def test_chunked_body_over_limit_rejected(self) -> None:
        # No Content-Length header at all: byte counting must catch it.
        app = BodyLimitMiddleware(_echo_app, max_body_size=10)
        status, body = await _call(app, _scope(), [b"123456", b"78901"])
        assert status == 413
        assert json.loads(body)["code"] == "payload_too_large"

    @pytest.mark.asyncio
    async def test_lying_content_length_rejected(self) -> None:
        app = BodyLimitMiddleware(_echo_app, max_body_size=10)
        scope = _scope(headers=[(b"content-length", b"5")])
        status, _ = await _call(app, scope, [b"x" * 11])
        assert status == 413

    @pytest.mark.asyncio
    async def test_declared_oversize_rejected_without_reading(self) -> None:
        app = BodyLimitMiddleware(_echo_app, max_body_size=10)
        scope = _scope(headers=[(b"content-length", b"9999")])
        status, _ = await _call(app, scope, [b"small"])
        assert status == 413

    @pytest.mark.asyncio
    async def test_body_at_limit_replayed_intact(self) -> None:
        app = BodyLimitMiddleware(_echo_app, max_body_size=10)
        status, body = await _call(app, _scope(), [b"12345", b"67890"])
        assert status == 200
        assert json.loads(body)["received"] == 10

    @pytest.mark.asyncio
    async def test_invalid_content_length_counted_not_crash(self) -> None:
        app = BodyLimitMiddleware(_echo_app, max_body_size=10)
        scope = _scope(headers=[(b"content-length", b"not-a-number")])
        status, body = await _call(app, scope, [b"ok"])
        assert status == 200
        assert json.loads(body)["received"] == 2

    @pytest.mark.asyncio
    async def test_mounted_in_app_with_configured_limit(self) -> None:
        async with _client(_settings(MAX_REQUEST_BODY_BYTES=16)) as client:
            response = await client.post(
                "/api/v1/auth/login",
                content=b'{"email": "a@b.c", "password": "long-enough-password"}',
                headers={"content-type": "application/json"},
            )
            assert response.status_code == 413
            assert response.json()["code"] == "payload_too_large"


class TestTimeout:
    @pytest.mark.asyncio
    async def test_slow_handler_gets_504(self) -> None:
        async def slow(scope: Any, receive: Any, send: Any) -> None:
            await asyncio.sleep(5)

        app = TimeoutMiddleware(slow, timeout_seconds=0.05)
        status, body = await _call(app, _scope(path="/slow", method="GET"), [])
        assert status == 504
        assert json.loads(body)["code"] == "request_timeout"

    @pytest.mark.asyncio
    async def test_fast_handler_unaffected(self) -> None:
        app = TimeoutMiddleware(_echo_app, timeout_seconds=5)
        status, _ = await _call(app, _scope(), [b"hi"])
        assert status == 200

    @pytest.mark.asyncio
    async def test_health_and_stream_exempt(self) -> None:
        async def slow(scope: Any, receive: Any, send: Any) -> None:
            await asyncio.sleep(0.2)
            await _echo_app(scope, receive, send)

        app = TimeoutMiddleware(slow, timeout_seconds=0.05)
        for path in ("/healthz", "/readyz", "/api/v1/chat/stream"):
            status, _ = await _call(app, _scope(path=path), [b"hi"])
            assert status == 200, path

    @pytest.mark.asyncio
    async def test_zero_disables(self) -> None:
        async def slow(scope: Any, receive: Any, send: Any) -> None:
            await asyncio.sleep(0.1)
            await _echo_app(scope, receive, send)

        app = TimeoutMiddleware(slow, timeout_seconds=0)
        status, _ = await _call(app, _scope(path="/slow"), [b"hi"])
        assert status == 200


class TestAuthMiddleware:
    @pytest.mark.asyncio
    async def test_valid_token_sets_state(self) -> None:
        user_id, org_id, family_id = uuid4(), uuid4(), uuid4()
        token = create_access_token(user_id, org_id, family_id)
        app = AuthMiddleware(_echo_app)
        scope = _scope(headers=[(b"authorization", f"Bearer {token}".encode())])
        status, body = await _call(app, scope, [b"hi"])
        assert status == 200
        state = json.loads(body)["state"]
        assert state["user_id"] == str(user_id)
        assert state["organization_id"] == str(org_id)

    @pytest.mark.asyncio
    async def test_invalid_token_is_anonymous_not_trusted(self) -> None:
        app = AuthMiddleware(_echo_app)
        scope = _scope(headers=[(b"authorization", b"Bearer garbage")])
        status, body = await _call(app, scope, [b"hi"])
        assert status == 200  # middleware never rejects; route deps do
        state = json.loads(body)["state"]
        assert state["user_id"] is None
        assert state["organization_id"] is None

    @pytest.mark.asyncio
    async def test_no_token_anonymous_and_health_still_public(self) -> None:
        async with _client(_settings()) as client:
            assert (await client.get("/healthz")).status_code == 200
            # Protected route still enforced by its dependency.
            assert (await client.get("/api/v1/auth/me")).status_code == 401
