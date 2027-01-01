"""Self-healing tests: classification, breaker, watchdog, diagnosis, API."""

import uuid

import httpx
import pytest

from omnexa.core.config import Settings
from omnexa.domains.self_healing.circuit import CircuitBreaker, CircuitState
from omnexa.domains.self_healing.classifier import (
    ErrorClass,
    classify_exception,
    classify_http_status,
    owner_action,
)
from omnexa.domains.self_healing.service import ProviderWatchdog, diagnose, probe_provider


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "_env_file": None,
        "DATABASE_URL": "postgresql+psycopg://u:p@localhost:5432/omnexa_test",
        "AUTH_ACCESS_TOKEN_SECRET": "unused-self-healing-tests-32-chars!!",
        "AI_PROVIDER": "omniroute",
        "OMNIROUTE_BASE_URL": "http://omni.test/api/v1",
        "OMNIROUTE_API_KEY": "gw-key",
        "OMNIROUTE_MODEL": "auto",
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


def _client(handler) -> httpx.AsyncClient:  # type: ignore[no-untyped-def]
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


class TestClassifier:
    @pytest.mark.parametrize(
        ("status", "expected"),
        [
            (200, ErrorClass.OK),
            (401, ErrorClass.AUTH),
            (403, ErrorClass.AUTH),
            (404, ErrorClass.NO_MODEL),
            (429, ErrorClass.RATE_LIMITED),
            (500, ErrorClass.SERVER_ERROR),
            (503, ErrorClass.SERVER_ERROR),
            (418, ErrorClass.UNKNOWN),
        ],
    )
    def test_http_status(self, status: int, expected: ErrorClass) -> None:
        assert classify_http_status(status) is expected

    def test_exceptions_and_owner_actions(self) -> None:
        assert classify_exception(httpx.ConnectError("x")) is ErrorClass.UNREACHABLE
        assert classify_exception(httpx.ReadTimeout("x")) is ErrorClass.TIMEOUT
        assert "OMNIROUTE_API_KEY" in (owner_action(ErrorClass.AUTH) or "")
        assert "onboarding" in (owner_action(ErrorClass.NO_MODEL) or "")
        assert owner_action(ErrorClass.OK) is None


class TestCircuitBreaker:
    def test_opens_half_open_recovers(self) -> None:
        breaker = CircuitBreaker(failure_threshold=2, cooldown_seconds=0)
        assert breaker.allow()
        breaker.record_failure()
        breaker.record_failure()
        assert breaker.state is CircuitState.HALF_OPEN  # cooldown elapsed
        assert breaker.allow()  # one probe
        assert not breaker.allow()  # second concurrent probe refused
        breaker.record_success()
        assert breaker.state is CircuitState.CLOSED

    def test_release_probe_unsticks_half_open(self) -> None:
        breaker = CircuitBreaker(failure_threshold=1, cooldown_seconds=0)
        breaker.record_failure()
        assert breaker.allow()  # probe
        breaker.release_probe()  # auth error / cancellation outcome
        assert breaker.allow()  # not stuck half-open forever


class TestProbe:
    @pytest.mark.asyncio
    async def test_ok_with_models(self) -> None:
        async with _client(
            lambda r: httpx.Response(200, json={"data": [{"id": "auto"}]})
        ) as client:
            result = await probe_provider(_settings(), client=client)
        assert result.ok and result.models == ["auto"]

    @pytest.mark.asyncio
    async def test_auth_error_is_owner_action(self) -> None:
        async with _client(lambda r: httpx.Response(401, json={})) as client:
            result = await probe_provider(_settings(), client=client)
        assert result.error_class is ErrorClass.AUTH

    @pytest.mark.asyncio
    async def test_no_models(self) -> None:
        async with _client(lambda r: httpx.Response(200, json={"data": []})) as client:
            result = await probe_provider(_settings(), client=client)
        assert result.error_class is ErrorClass.NO_MODEL

    @pytest.mark.asyncio
    async def test_unreachable(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("down", request=request)

        async with _client(handler) as client:
            result = await probe_provider(_settings(), client=client)
        assert result.error_class is ErrorClass.UNREACHABLE


class TestWatchdog:
    @pytest.mark.asyncio
    async def test_retry_recovers_and_records_auto_fix(self, monkeypatch) -> None:  # type: ignore[no-untyped-def]
        from omnexa.domains.self_healing import service
        from omnexa.domains.self_healing.service import ProbeResult

        calls = {"n": 0}

        async def flaky(cfg: Settings, **kw: object) -> ProbeResult:
            calls["n"] += 1
            if calls["n"] < 3:
                return ProbeResult(False, ErrorClass.SERVER_ERROR, "HTTP 503")
            return ProbeResult(True, ErrorClass.OK, "reachable", ["auto"])

        monkeypatch.setattr(service, "probe_provider", flaky)
        watchdog = ProviderWatchdog(_settings())
        result = await watchdog.check_once(base_delay=0)
        assert result.ok and "retry" in (watchdog.last_auto_fix or "")

    @pytest.mark.asyncio
    async def test_fallback_model_auto_fix(self, monkeypatch) -> None:  # type: ignore[no-untyped-def]
        from omnexa.domains.self_healing import service
        from omnexa.domains.self_healing.service import ProbeResult

        async def ok(cfg: Settings, **kw: object) -> ProbeResult:
            return ProbeResult(True, ErrorClass.OK, "reachable", ["real-model"])

        monkeypatch.setattr(service, "probe_provider", ok)
        watchdog = ProviderWatchdog(_settings(OMNIROUTE_MODEL="missing-model"))
        await watchdog.check_once()
        assert watchdog.runtime_model_override == "real-model"

    @pytest.mark.asyncio
    async def test_diagnose_reports_owner_action(self, monkeypatch) -> None:  # type: ignore[no-untyped-def]
        from omnexa.domains.self_healing import service
        from omnexa.domains.self_healing.service import ProbeResult

        async def auth(cfg: Settings, **kw: object) -> ProbeResult:
            return ProbeResult(False, ErrorClass.AUTH, "HTTP 401")

        monkeypatch.setattr(service, "probe_provider", auth)
        cfg = _settings()
        status = await diagnose(cfg, ProviderWatchdog(cfg), trigger="login")
        assert status["error_class"] == "auth"
        assert "OMNIROUTE_API_KEY" in status["owner_action"]
        assert status["diagnostic_steps"]


@pytest.mark.asyncio
async def test_status_endpoint(async_client) -> None:  # type: ignore[no-untyped-def]
    registration = await async_client.post(
        "/api/v1/auth/register",
        json={"email": f"self-healing-{uuid.uuid4().hex}@example.com", "password": "password123"},
    )
    token = registration.json()["tokens"]["access_token"]
    response = await async_client.get(
        "/api/v1/self-healing/status",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    body = response.json()
    assert "circuit_state" in body and "provider" in body
