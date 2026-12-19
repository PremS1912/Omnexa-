"""Web search providers (Phase 11).

One real adapter (Brave Search REST API, fixed host, API key in the
``X-Subscription-Token`` header, bounded timeout, no redirects, no
environment proxy trust) behind a small protocol, plus an explicit
fake for non-production use only. The factory fails closed.
"""

from __future__ import annotations

from typing import Any, Protocol
from urllib.parse import urlparse

import httpx

from omnexa.core.config import Settings
from omnexa.domains.search.exceptions import (
    SearchNotConfigured,
    SearchProviderError,
    SearchTimeout,
)
from omnexa.domains.search.schemas import SearchResult

BRAVE_SEARCH_URL = "https://api.search.brave.com/res/v1/web/search"


class SearchProvider(Protocol):
    """A web search backend returning normalized, sourced results."""

    name: str
    is_fake: bool

    async def search(self, query: str, max_results: int) -> list[SearchResult]:
        """Return up to ``max_results`` results for ``query``."""
        ...


def _source_of(url: str, fallback: str = "") -> str:
    host = urlparse(url).hostname
    return host or fallback


class BraveSearchProvider:
    """Brave Search API adapter (fixed host; key never in the URL)."""

    name = "brave"
    is_fake = False

    def __init__(
        self,
        api_key: str,
        *,
        timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key
        self._timeout = timeout_seconds
        self._transport = transport

    async def search(self, query: str, max_results: int) -> list[SearchResult]:
        headers = {
            "Accept": "application/json",
            "X-Subscription-Token": self._api_key,
        }
        params: dict[str, str | int] = {"q": query, "count": max_results}
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(self._timeout),
                follow_redirects=False,
                trust_env=False,
                transport=self._transport,
            ) as client:
                response = await client.get(BRAVE_SEARCH_URL, headers=headers, params=params)
        except httpx.TimeoutException as exc:
            raise SearchTimeout() from exc
        except httpx.HTTPError as exc:
            raise SearchProviderError() from exc

        if response.status_code != 200:
            raise SearchProviderError(
                message=f"The web search provider returned HTTP {response.status_code}."
            )
        try:
            payload: Any = response.json()
        except ValueError as exc:
            raise SearchProviderError() from exc
        return self._normalize(payload, max_results)

    @staticmethod
    def _normalize(payload: Any, max_results: int) -> list[SearchResult]:
        if not isinstance(payload, dict):
            raise SearchProviderError()
        web = payload.get("web")
        if web is None:
            # A well-formed response with no web section = no results,
            # not an error and never invented results.
            return []
        if not isinstance(web, dict):
            raise SearchProviderError()
        raw_results = web.get("results", [])
        if not isinstance(raw_results, list):
            raise SearchProviderError()

        results: list[SearchResult] = []
        for raw in raw_results:
            if not isinstance(raw, dict):
                continue
            url = str(raw.get("url") or "").strip()
            title = str(raw.get("title") or "").strip()
            if not url or not title:
                continue
            if urlparse(url).scheme not in ("http", "https"):
                continue
            profile = raw.get("profile")
            profile_name = ""
            if isinstance(profile, dict):
                profile_name = str(profile.get("name") or "")
            published = raw.get("page_age") or raw.get("age")
            results.append(
                SearchResult(
                    title=title,
                    url=url,
                    snippet=str(raw.get("description") or ""),
                    source=_source_of(url, profile_name),
                    published_at=str(published) if published else None,
                    rank=len(results) + 1,
                )
            )
            if len(results) >= max_results:
                break
        return results


class FakeSearchProvider:
    """Deterministic, clearly-labelled fake results.

    Only reachable when ``SEARCH_PROVIDER=fake`` is set explicitly
    outside production (the factory enforces both). Every result is
    marked ``source="fake"`` on an ``example.invalid`` URL.
    """

    name = "fake"
    is_fake = True

    async def search(self, query: str, max_results: int) -> list[SearchResult]:
        return [
            SearchResult(
                title=f"[fake] Result {i} for: {query}",
                url=f"https://example.invalid/fake-search/{i}",
                snippet="Fake search result for local development/tests only.",
                source="fake",
                published_at=None,
                rank=i,
            )
            for i in range(1, max_results + 1)
        ]


def build_search_provider(
    settings: Settings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> SearchProvider:
    """Build the configured provider, or fail closed with 503.

    - unset/empty provider -> not configured
    - ``brave`` without a key -> not configured
    - ``fake`` in production -> not configured (never fake in prod)
    - unknown provider name -> not configured (misconfiguration)
    """
    provider = settings.search_provider.strip().lower()
    is_production = settings.app_env.lower() == "production"
    if provider in ("", "none", "disabled"):
        raise SearchNotConfigured()
    if provider == "brave":
        if not settings.search_api_key.strip():
            raise SearchNotConfigured(
                message=("Web search provider 'brave' is selected but SEARCH_API_KEY is not set.")
            )
        return BraveSearchProvider(
            settings.search_api_key,
            timeout_seconds=settings.search_timeout_seconds,
            transport=transport,
        )
    if provider == "fake":
        if is_production:
            raise SearchNotConfigured(
                message="The fake web search provider is not allowed in production."
            )
        return FakeSearchProvider()
    raise SearchNotConfigured(
        message=f"Unknown SEARCH_PROVIDER '{provider}'; web search is disabled."
    )


def search_status(settings: Settings) -> tuple[bool, str | None, str | None]:
    """(available, provider, reason) without constructing a client."""
    try:
        provider = build_search_provider(settings)
    except SearchNotConfigured as exc:
        return False, None, exc.message
    return True, provider.name, None
