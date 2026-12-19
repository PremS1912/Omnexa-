"""Trusted-host enforcement tests (production / Render deploy).

Regression coverage for the hardcoded ``api.omnexa.invalid`` allowlist that
rejected every production request — including Render's /healthz health
check — with HTTP 400. Hosts now come from TRUSTED_HOSTS, and the health
endpoints are exempt so platform probes always work.
"""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import pytest
from httpx import ASGITransport, AsyncClient

from omnexa.core.config import Settings
from omnexa.main import create_app

RENDER_HOST = "omnexa-api.onrender.com"
UNKNOWN_HOST = "evil.example.com"
# A path with no route: reaching routing (404) instead of the host check
# (400) proves the Host was accepted, without needing auth or a database.
UNROUTED_PATH = "/api/v1/no-such-route"


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "APP_ENV": "production",
        "DATABASE_URL": "postgresql://u:p@localhost:5432/omnexa_test",
        "AUTH_ACCESS_TOKEN_SECRET": "test-secret-at-least-32-characters-long",
        "INTEGRATION_ENCRYPTION_KEY": "test-encryption-key-0123456789abcdef",
        "CORS_ORIGINS": ["https://omnexa-web.onrender.com"],
        "TRUSTED_HOSTS": [RENDER_HOST],
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


@asynccontextmanager
async def _client(settings: Settings, host: str) -> AsyncGenerator[AsyncClient, None]:
    app = create_app(settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url=f"https://{host}") as client:
        yield client


class TestProductionTrustedHosts:
    @pytest.mark.asyncio
    async def test_configured_host_accepted(self) -> None:
        async with _client(_settings(), RENDER_HOST) as client:
            health = await client.get("/healthz")
            assert health.status_code == 200
            assert health.json()["status"] == "healthy"
            # Accepted host reaches routing instead of the 400 host check.
            assert (await client.get(UNROUTED_PATH)).status_code == 404

    @pytest.mark.asyncio
    async def test_unknown_host_rejected_on_api_routes(self) -> None:
        async with _client(_settings(), UNKNOWN_HOST) as client:
            response = await client.get(UNROUTED_PATH)
            assert response.status_code == 400
            assert "Invalid host header" in response.text

    @pytest.mark.asyncio
    async def test_health_endpoints_exempt_for_unknown_host(self) -> None:
        """Render health checks pass even if the Host is not allowlisted."""
        async with _client(_settings(), UNKNOWN_HOST) as client:
            health = await client.get("/healthz")
            assert health.status_code == 200
            assert health.json()["status"] == "healthy"
            # /readyz reports DB state in the body; it must not be the
            # 400 host rejection either. (503 when the DB is down is
            # correct readiness behaviour, distinct from host rejection.)
            ready = await client.get("/readyz")
            assert ready.status_code in (200, 503)
            assert "checks" in ready.json()

    @pytest.mark.asyncio
    async def test_production_without_trusted_hosts_fails_closed(self) -> None:
        """No TRUSTED_HOSTS in production: health works, API routes 400."""
        async with _client(_settings(TRUSTED_HOSTS=[]), RENDER_HOST) as client:
            assert (await client.get("/healthz")).status_code == 200
            assert (await client.get(UNROUTED_PATH)).status_code == 400

    @pytest.mark.asyncio
    async def test_wildcard_host_pattern(self) -> None:
        settings = _settings(TRUSTED_HOSTS=["*.onrender.com"])
        async with _client(settings, "omnexa-api-x7k2.onrender.com") as client:
            assert (await client.get(UNROUTED_PATH)).status_code == 404
        async with _client(settings, UNKNOWN_HOST) as client:
            assert (await client.get(UNROUTED_PATH)).status_code == 400
        # The bare domain is not a subdomain of itself.
        async with _client(settings, "onrender.com") as client:
            assert (await client.get(UNROUTED_PATH)).status_code == 400

    @pytest.mark.asyncio
    async def test_host_header_case_insensitive(self) -> None:
        async with _client(_settings(), RENDER_HOST.upper()) as client:
            assert (await client.get(UNROUTED_PATH)).status_code == 404

    @pytest.mark.asyncio
    async def test_development_without_trusted_hosts_allows_any_host(self) -> None:
        settings = _settings(APP_ENV="development", TRUSTED_HOSTS=[])
        async with _client(settings, UNKNOWN_HOST) as client:
            assert (await client.get(UNROUTED_PATH)).status_code == 404


class TestTrustedHostsParsing:
    def test_json_list_from_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("TRUSTED_HOSTS", '["omnexa-api.onrender.com", "*.example.com"]')
        assert _settings_from_env(monkeypatch).trusted_hosts == [
            "omnexa-api.onrender.com",
            "*.example.com",
        ]

    def test_comma_separated_from_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("TRUSTED_HOSTS", "omnexa-api.onrender.com, api.example.com")
        assert _settings_from_env(monkeypatch).trusted_hosts == [
            "omnexa-api.onrender.com",
            "api.example.com",
        ]

    def test_entries_normalized(self) -> None:
        settings = _settings(
            TRUSTED_HOSTS=[
                "HTTPS://Omnexa-API.OnRender.com:443/",
                " omnexa-api.onrender.com ",
                "",
            ]
        )
        assert settings.trusted_hosts == [RENDER_HOST]

    def test_empty_env_value_is_empty_list(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("TRUSTED_HOSTS", "")
        assert _settings_from_env(monkeypatch).trusted_hosts == []

    def test_invalid_json_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("TRUSTED_HOSTS", '["omnexa-api.onrender.com"')
        with pytest.raises(ValueError, match="TRUSTED_HOSTS"):
            _settings_from_env(monkeypatch)


def _settings_from_env(monkeypatch: pytest.MonkeyPatch) -> Settings:
    """Settings built from the environment (TRUSTED_HOSTS already set)."""
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost:5432/omnexa_test")
    monkeypatch.setenv("AUTH_ACCESS_TOKEN_SECRET", "test-secret-at-least-32-characters-long")
    monkeypatch.setenv("INTEGRATION_ENCRYPTION_KEY", "test-encryption-key-0123456789abcdef")
    return Settings()  # type: ignore[call-arg]
