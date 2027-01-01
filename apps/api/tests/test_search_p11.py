"""P11 — Web search tests.

No network: the Brave adapter is exercised through an httpx
MockTransport. Disabled / fake-in-production / unknown-provider
behaviour is asserted at factory and API level; the no-key
DuckDuckGo fallback has its own suite (test_search_fallback.py).
"""

import uuid
from typing import Any

import httpx
import pytest
from httpx import AsyncClient

from omnexa.core.config import Settings, get_settings
from omnexa.domains.search.deps import get_search_service
from omnexa.domains.search.exceptions import (
    SearchNotConfigured,
    SearchProviderError,
    SearchTimeout,
)
from omnexa.domains.search.providers import (
    BRAVE_SEARCH_URL,
    BraveSearchProvider,
    DuckDuckGoLiteSearchProvider,
    FakeSearchProvider,
    build_search_provider,
)
from omnexa.domains.search.service import SearchService
from omnexa.main import app

BRAVE_PAYLOAD: dict[str, Any] = {
    "web": {
        "results": [
            {
                "title": "Salesforce Agentforce overview",
                "url": "https://www.salesforce.com/agentforce/",
                "description": "Build autonomous agents.",
                "page_age": "2026-12-01T00:00:00",
                "profile": {"name": "Salesforce"},
            },
            {
                "title": "Second result",
                "url": "https://example.com/page",
                "description": "Another snippet.",
            },
            {"title": "Dropped: no URL"},
            {"title": "Dropped: bad scheme", "url": "javascript:alert(1)"},
        ]
    }
}


def _settings(**overrides: Any) -> Settings:
    return get_settings().model_copy(update=overrides)


async def _register(client: AsyncClient, label: str) -> str:
    email = f"{label}-{uuid.uuid4().hex[:8]}@example.com"
    reg = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": "password123"}
    )
    assert reg.status_code in (200, 201), reg.text
    return str(reg.json()["tokens"]["access_token"])


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_brave_adapter_normalizes_results_via_mock_transport() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["token"] = request.headers.get("X-Subscription-Token")
        seen["q"] = request.url.params.get("q")
        seen["count"] = request.url.params.get("count")
        return httpx.Response(200, json=BRAVE_PAYLOAD)

    provider = BraveSearchProvider(
        "test-key-not-real",
        timeout_seconds=5.0,
        transport=httpx.MockTransport(handler),
    )
    results = await provider.search("salesforce agentforce", 10)

    # Fixed host, key in header (never in URL), bounded count param.
    assert seen["url"].startswith(BRAVE_SEARCH_URL)
    assert "test-key-not-real" not in seen["url"]
    assert seen["token"] == "test-key-not-real"
    assert seen["q"] == "salesforce agentforce"
    assert seen["count"] == "10"

    assert len(results) == 2  # malformed entries dropped, not invented
    first = results[0]
    assert first.title == "Salesforce Agentforce overview"
    assert first.url == "https://www.salesforce.com/agentforce/"
    assert first.snippet == "Build autonomous agents."
    assert first.source == "www.salesforce.com"
    assert first.published_at == "2026-12-01T00:00:00"
    assert first.rank == 1
    assert results[1].rank == 2


@pytest.mark.asyncio
async def test_brave_adapter_errors_are_typed_and_honest() -> None:
    def http_error(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "rate limited, key=test-key-not-real"})

    provider = BraveSearchProvider("test-key-not-real", transport=httpx.MockTransport(http_error))
    with pytest.raises(SearchProviderError) as excinfo:
        await provider.search("anything", 5)
    assert excinfo.value.status_code == 502
    assert "test-key-not-real" not in excinfo.value.message  # upstream body not echoed

    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    provider = BraveSearchProvider("k", transport=httpx.MockTransport(timeout))
    with pytest.raises(SearchTimeout):
        await provider.search("anything", 5)

    def garbage(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"not json")

    provider = BraveSearchProvider("k", transport=httpx.MockTransport(garbage))
    with pytest.raises(SearchProviderError):
        await provider.search("anything", 5)

    def empty(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"query": {"original": "zzz"}})

    provider = BraveSearchProvider("k", transport=httpx.MockTransport(empty))
    assert await provider.search("zzz", 5) == []  # no results, none invented


def test_factory_fails_closed() -> None:
    # No key: labelled DuckDuckGo fallback, not a failure.
    for provider_name in ("", "auto", "brave"):
        fallback = build_search_provider(
            _settings(search_provider=provider_name, search_api_key="")
        )
        assert isinstance(fallback, DuckDuckGoLiteSearchProvider)
        assert fallback.name == "duckduckgo-lite"
        assert fallback.is_fake is False
    with pytest.raises(SearchNotConfigured):
        build_search_provider(_settings(search_provider="disabled", search_api_key=""))
    with pytest.raises(SearchNotConfigured):
        build_search_provider(
            _settings(app_env="production", search_provider="fake", search_api_key="")
        )
    with pytest.raises(SearchNotConfigured):
        build_search_provider(_settings(search_provider="nope", search_api_key="k"))

    brave = build_search_provider(_settings(search_provider="brave", search_api_key="k"))
    assert isinstance(brave, BraveSearchProvider)
    assert brave.is_fake is False

    fake = build_search_provider(
        _settings(app_env="development", search_provider="fake", search_api_key="")
    )
    assert isinstance(fake, FakeSearchProvider)
    assert fake.is_fake is True


@pytest.mark.asyncio
async def test_search_api_unconfigured_is_503_not_fake(async_client: AsyncClient) -> None:
    token = await _register(async_client, "p11off")
    app.dependency_overrides[get_settings] = lambda: _settings(
        search_provider="disabled", search_api_key=""
    )
    try:
        response = await async_client.post(
            "/api/v1/search", headers=_auth(token), json={"query": "salesforce"}
        )
        assert response.status_code == 503, response.text
        assert response.json()["code"] == "search.not_configured"

        status = await async_client.get("/api/v1/search/status", headers=_auth(token))
        assert status.status_code == 200
        assert status.json()["available"] is False
        assert status.json()["provider"] is None
    finally:
        app.dependency_overrides.pop(get_settings, None)

    anon = await async_client.post("/api/v1/search", json={"query": "x"})
    assert anon.status_code in (401, 403)


@pytest.mark.asyncio
async def test_search_api_fake_only_when_explicit_and_labelled(
    async_client: AsyncClient,
) -> None:
    token = await _register(async_client, "p11fake")
    app.dependency_overrides[get_settings] = lambda: _settings(
        app_env="development", search_provider="fake", search_api_key=""
    )
    try:
        response = await async_client.post(
            "/api/v1/search",
            headers=_auth(token),
            json={"query": "agentforce", "max_results": 3},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["provider"] == "fake"
        assert body["is_fake"] is True
        assert body["total"] == 3
        assert all(r["source"] == "fake" for r in body["results"])
    finally:
        app.dependency_overrides.pop(get_settings, None)

    # Same explicit fake in production: 503.
    app.dependency_overrides[get_settings] = lambda: _settings(
        app_env="production", search_provider="fake", search_api_key=""
    )
    try:
        response = await async_client.post(
            "/api/v1/search", headers=_auth(token), json={"query": "agentforce"}
        )
        assert response.status_code == 503, response.text
    finally:
        app.dependency_overrides.pop(get_settings, None)


@pytest.mark.asyncio
async def test_search_api_brave_via_mocked_transport(async_client: AsyncClient) -> None:
    token = await _register(async_client, "p11brave")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=BRAVE_PAYLOAD)

    async def _service() -> SearchService:
        return SearchService(BraveSearchProvider("k", transport=httpx.MockTransport(handler)))

    app.dependency_overrides[get_search_service] = _service
    try:
        response = await async_client.post(
            "/api/v1/search",
            headers=_auth(token),
            json={"query": "salesforce agentforce", "max_results": 5},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["provider"] == "brave"
        assert body["is_fake"] is False
        assert body["results"][0]["source"] == "www.salesforce.com"
    finally:
        app.dependency_overrides.pop(get_search_service, None)
