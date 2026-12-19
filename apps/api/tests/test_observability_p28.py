"""P28 — observability: error hooks, tracing spans, audit, readiness.

Honest scope under test: in-process accounting and structured logs.
No external tracker/tracer is configured or faked.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from omnexa.core.config import Settings
from omnexa.main import create_app
from omnexa.observability.audit import audit_event
from omnexa.observability.errors import ErrorTracker
from omnexa.observability.metrics import MetricsRegistry
from omnexa.observability.tracing import current_span, start_span


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "APP_ENV": "development",
        "DATABASE_URL": "postgresql+psycopg://omnexa:changeme@127.0.0.1:1/omnexa",
        "AUTH_ACCESS_TOKEN_SECRET": "test-secret-at-least-32-characters-long",
        "INTEGRATION_ENCRYPTION_KEY": "test-encryption-key-0123456789abcdef",
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


class TestErrorTracker:
    def test_counts_recent_and_no_message_leak(self) -> None:
        tracker = ErrorTracker(max_recent=2)
        for _ in range(3):
            tracker.record(
                ValueError("sensitive user data"),
                path="/api/v1/things",
                correlation_id="corr-1",
            )
        snapshot = tracker.snapshot()
        assert snapshot["total_errors"] == 3
        assert snapshot["counts_by_code"] == {"ValueError": 3}
        assert len(snapshot["recent"]) == 2  # bounded ring
        assert "sensitive" not in str(snapshot)

    def test_hooks_called_and_failures_swallowed(self) -> None:
        tracker = ErrorTracker()
        seen: list[tuple[str, dict[str, Any]]] = []

        def good_hook(exc: BaseException, context: dict[str, Any]) -> None:
            seen.append((type(exc).__name__, context))

        def bad_hook(exc: BaseException, context: dict[str, Any]) -> None:
            raise RuntimeError("tracker down")

        tracker.register_hook(bad_hook)
        tracker.register_hook(good_hook)
        tracker.record(RuntimeError("boom"), path="/x", correlation_id="c2")
        assert seen == [
            ("RuntimeError", {"code": "RuntimeError", "path": "/x", "correlation_id": "c2"})
        ]
        snapshot = tracker.snapshot()
        assert snapshot["hooks_registered"] == 2
        assert snapshot["hook_failures"] == 1


class TestTracing:
    def test_nested_spans_share_trace(self) -> None:
        assert current_span() is None
        with start_span("outer") as outer:
            assert current_span() is outer
            with start_span("inner") as inner:
                assert inner.trace_id == outer.trace_id
                assert inner.parent_span_id == outer.span_id
            assert current_span() is outer
        assert current_span() is None

    def test_span_reraises(self) -> None:
        with pytest.raises(ValueError), start_span("failing"):
            raise ValueError("nope")
        assert current_span() is None


class TestAudit:
    def test_redacts_sensitive_metadata(self) -> None:
        actor = uuid.uuid4()
        record = audit_event(
            "auth.login",
            outcome="failure",
            actor_id=actor,
            metadata={
                "password": "hunter2",
                "refresh_token": "abc",
                "nested": {"api_key": "xyz", "ip": "127.0.0.1"},
                "reason": "bad_password",
            },
        )
        assert record["event"] == "auth.login"
        assert record["actor_id"] == str(actor)
        assert record["metadata"]["password"] == "[redacted]"
        assert record["metadata"]["refresh_token"] == "[redacted]"
        assert record["metadata"]["nested"] == {"api_key": "[redacted]", "ip": "127.0.0.1"}
        assert record["metadata"]["reason"] == "bad_password"


def test_metrics_status_classes() -> None:
    registry = MetricsRegistry()
    registry.record("GET /a", 200, 1.0)
    registry.record("GET /a", 404, 1.0)
    registry.record("GET /a", 503, 1.0)
    registry.record("GET /a", 302, 1.0)
    snapshot = registry.snapshot()
    assert snapshot["status_classes"] == {
        "2xx": 1,
        "3xx": 1,
        "4xx": 1,
        "5xx": 1,
        "other": 0,
    }
    assert snapshot["total_server_errors"] == 1


@pytest.mark.asyncio
async def test_readyz_not_ready_when_database_down() -> None:
    app = create_app(_settings())  # DATABASE_URL port 1: nothing listening
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        health = await client.get("/healthz")
        assert health.status_code == 200  # liveness independent of DB
        assert health.json()["uptime_seconds"] >= 0
        assert health.headers["X-Trace-Id"]

        ready = await client.get("/readyz")
        assert ready.status_code == 503
        body = ready.json()
        assert body["status"] == "not_ready"
        checks = {c["name"]: c for c in body["checks"]}
        assert checks["database"]["status"] == "fail"
        assert "latency_ms" in checks["database"]
        assert checks["ai_provider"]["status"] == "degraded"
        assert "changeme" not in ready.text  # no credential leak


@pytest.mark.asyncio
async def test_unhandled_exception_tracked() -> None:
    app = create_app(_settings())

    @app.get("/boom-test-route")
    async def boom() -> None:
        raise RuntimeError("kaboom with user data")

    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://testserver",
    ) as client:
        response = await client.get("/boom-test-route")
    assert response.status_code == 500
    assert "kaboom" not in response.text
    snapshot = app.state.error_tracker.snapshot()
    assert snapshot["total_errors"] == 1
    assert snapshot["counts_by_code"] == {"RuntimeError": 1}
    assert snapshot["recent"][0]["path"] == "/boom-test-route"
