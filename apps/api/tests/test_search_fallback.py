"""Search fallback: Brave with a key, DuckDuckGo lite/html without.

No network: every HTTP call goes through httpx MockTransport and the
handler asserts only fixed DuckDuckGo/Brave hosts are ever requested.
"""

import uuid
from typing import Any

import httpx
import pytest
from httpx import AsyncClient

from omnexa.core.config import Settings, get_settings
from omnexa.domains.search.exceptions import (
    SearchNotConfigured,
    SearchProviderError,
    SearchTimeout,
)
from omnexa.domains.search.providers import (
    BRAVE_SEARCH_URL,
    DUCKDUCKGO_HTML_URL,
    DUCKDUCKGO_LITE_URL,
    BraveSearchProvider,
    DuckDuckGoLiteSearchProvider,
    build_search_provider,
    parse_duckduckgo_html,
    search_status,
)
from omnexa.main import app

LITE_HTML = """
<html><body><table>
<tr><td><a rel="nofollow" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.salesforce.com%2Fagentforce%2F&amp;rut=abc" class='result-link'>Salesforce <b>Agentforce</b> overview</a></td></tr>
<tr><td class='result-snippet'>Build autonomous agents &amp; workflows.</td></tr>
<tr><td><a rel="nofollow" href="https://example.com/page" class='result-link'>Second result</a></td></tr>
<tr><td class='result-snippet'>Another snippet.</td></tr>
<tr><td><a href="https://example.com/page" class='result-link'>Duplicate URL dropped</a></td></tr>
<tr><td class='result-snippet'>Dupe snippet.</td></tr>
<tr><td><a href="javascript:alert(1)" class='result-link'>Bad scheme dropped</a></td></tr>
</table></body></html>
"""

HTML_HTML = """
<html><body>
<div class="result"><h2><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fdocs.example.org%2Fguide">Docs guide</a></h2>
<a class="result__snippet" href="//duckduckgo.com/l/?uddg=x">The <b>guide</b> snippet.</a>
<a class="result__url" href="//duckduckgo.com/l/?uddg=x">docs.example.org/guide</a></div>
<div class="result"><h2><a class="result__a" href="https://other.example.net/">Other</a></h2>
<a class="result__snippet">Other snippet.</a></div>
</body></html>
"""


def _settings(**overrides: Any) -> Settings:
    return get_settings().model_copy(update=overrides)


def test_parse_lite_markup() -> None:
    results = parse_duckduckgo_html(LITE_HTML, 10)
    assert len(results) == 2
    assert results[0].title == "Salesforce Agentforce overview"
    assert results[0].url == "https://www.salesforce.com/agentforce/"
    assert results[0].snippet == "Build autonomous agents & workflows."
    assert results[0].source == "www.salesforce.com"
    assert results[0].rank == 1
    assert results[1].url == "https://example.com/page"
    assert results[1].snippet == "Another snippet."
    assert parse_duckduckgo_html(LITE_HTML, 1)[0].rank == 1
    assert len(parse_duckduckgo_html(LITE_HTML, 1)) == 1


def test_parse_html_markup() -> None:
    results = parse_duckduckgo_html(HTML_HTML, 10)
    assert [r.url for r in results] == [
        "https://docs.example.org/guide",
        "https://other.example.net/",
    ]
    assert results[0].title == "Docs guide"
    assert results[0].snippet == "The guide snippet."
    assert results[1].snippet == "Other snippet."


def test_factory_brave_if_key_else_duckduckgo() -> None:
    brave = build_search_provider(_settings(search_provider="auto", search_api_key="k"))
    assert isinstance(brave, BraveSearchProvider)
    for provider_name in ("auto", "", "brave", "duckduckgo-lite"):
        fallback = build_search_provider(
            _settings(search_provider=provider_name, search_api_key="")
        )
        assert isinstance(fallback, DuckDuckGoLiteSearchProvider), provider_name
        assert fallback.name == "duckduckgo-lite"
    # Explicit DuckDuckGo wins even when a Brave key exists.
    explicit = build_search_provider(
        _settings(search_provider="duckduckgo-lite", search_api_key="k")
    )
    assert isinstance(explicit, DuckDuckGoLiteSearchProvider)
    with pytest.raises(SearchNotConfigured):
        build_search_provider(_settings(search_provider="disabled", search_api_key="k"))


def test_status_reports_actual_provider() -> None:
    assert search_status(_settings(search_provider="auto", search_api_key="")) == (
        True,
        "duckduckgo-lite",
        None,
    )
    assert search_status(_settings(search_provider="auto", search_api_key="k")) == (
        True,
        "brave",
        None,
    )
    available, provider, reason = search_status(
        _settings(search_provider="disabled", search_api_key="")
    )
    assert available is False
    assert provider is None
    assert reason and "disabled" in reason


@pytest.mark.asyncio
async def test_duckduckgo_lite_via_mock_transport() -> None:
    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, str(request.url)))
        assert request.url.host in ("lite.duckduckgo.com", "html.duckduckgo.com")
        return httpx.Response(200, text=LITE_HTML)

    provider = DuckDuckGoLiteSearchProvider(transport=httpx.MockTransport(handler))
    results = await provider.search("salesforce agentforce", 10)
    assert seen == [("POST", DUCKDUCKGO_LITE_URL)]
    assert results[0].url == "https://www.salesforce.com/agentforce/"


@pytest.mark.asyncio
async def test_duckduckgo_falls_back_lite_to_html() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        if request.url.host == "lite.duckduckgo.com":
            return httpx.Response(500, text="boom")
        return httpx.Response(200, text=HTML_HTML)

    provider = DuckDuckGoLiteSearchProvider(transport=httpx.MockTransport(handler))
    results = await provider.search("docs", 10)
    assert seen[0] == DUCKDUCKGO_LITE_URL
    assert seen[1].startswith(DUCKDUCKGO_HTML_URL)
    assert results[0].title == "Docs guide"


@pytest.mark.asyncio
async def test_duckduckgo_timeout_and_blocked_are_typed() -> None:
    calls = 0

    def timeout(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("slow", request=request)

    provider = DuckDuckGoLiteSearchProvider(transport=httpx.MockTransport(timeout))
    with pytest.raises(SearchTimeout):
        await provider.search("anything", 5)
    assert calls == 1  # no second wait on the fallback host

    def blocked(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>Please complete the captcha anomaly check</html>")

    provider = DuckDuckGoLiteSearchProvider(transport=httpx.MockTransport(blocked))
    with pytest.raises(SearchProviderError, match="blocked"):
        await provider.search("anything", 5)

    def empty(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html><body>No results.</body></html>")

    provider = DuckDuckGoLiteSearchProvider(transport=httpx.MockTransport(empty))
    assert await provider.search("zzz-no-match", 5) == []


@pytest.mark.asyncio
async def test_duckduckgo_redirects_stay_on_allowlist() -> None:
    seen_hosts: list[str] = []

    def evil_redirect(request: httpx.Request) -> httpx.Response:
        seen_hosts.append(request.url.host or "")
        return httpx.Response(302, headers={"Location": "https://169.254.169.254/latest/"})

    provider = DuckDuckGoLiteSearchProvider(transport=httpx.MockTransport(evil_redirect))
    with pytest.raises(SearchProviderError):
        await provider.search("anything", 5)
    # The metadata host was never requested; both DDG hosts refused it.
    assert seen_hosts == ["lite.duckduckgo.com", "html.duckduckgo.com"]

    def ok_redirect(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/lite/":
            return httpx.Response(302, headers={"Location": DUCKDUCKGO_HTML_URL + "?q=x"})
        return httpx.Response(200, text=HTML_HTML)

    provider = DuckDuckGoLiteSearchProvider(transport=httpx.MockTransport(ok_redirect))
    results = await provider.search("docs", 5)
    assert results and results[0].title == "Docs guide"


@pytest.mark.asyncio
async def test_search_status_api_reports_actual_provider(async_client: AsyncClient) -> None:
    email = f"searchfb-{uuid.uuid4().hex[:8]}@example.com"
    reg = await async_client.post(
        "/api/v1/auth/register", json={"email": email, "password": "password123"}
    )
    assert reg.status_code in (200, 201), reg.text
    headers = {"Authorization": f"Bearer {reg.json()['tokens']['access_token']}"}
    cases = [
        ({"search_provider": "auto", "search_api_key": ""}, True, "duckduckgo-lite"),
        ({"search_provider": "auto", "search_api_key": "brave-secret-key"}, True, "brave"),
        ({"search_provider": "disabled", "search_api_key": ""}, False, None),
    ]
    try:
        for overrides, available, provider_name in cases:
            app.dependency_overrides[get_settings] = lambda o=overrides: _settings(**o)
            response = await async_client.get("/api/v1/search/status", headers=headers)
            assert response.status_code == 200, response.text
            assert response.json()["available"] is available
            assert response.json()["provider"] == provider_name
            assert "brave-secret-key" not in response.text
    finally:
        app.dependency_overrides.pop(get_settings, None)
    assert BRAVE_SEARCH_URL.startswith("https://api.search.brave.com/")
