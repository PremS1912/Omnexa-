"""Web search providers (Phase 11).

Brave Search REST API (fixed host, API key in the
``X-Subscription-Token`` header) when ``SEARCH_API_KEY`` is set;
otherwise a no-key DuckDuckGo lite/html fallback labelled
``duckduckgo-lite``. Both use bounded timeouts, fixed hosts only
(SSRF-safe: user input is only ever a query parameter, result URLs are
never fetched, redirects are followed only within the DuckDuckGo
allowlist), and no environment proxy trust. Plus an explicit fake for
non-production use only. ``SEARCH_PROVIDER=disabled`` disables search.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser
from typing import Any, Protocol
from urllib.parse import parse_qs, urljoin, urlparse

import httpx

from omnexa.core.config import Settings
from omnexa.domains.search.exceptions import (
    SearchNotConfigured,
    SearchProviderError,
    SearchTimeout,
)
from omnexa.domains.search.schemas import SearchResult

BRAVE_SEARCH_URL = "https://api.search.brave.com/res/v1/web/search"
DUCKDUCKGO_LITE_URL = "https://lite.duckduckgo.com/lite/"
DUCKDUCKGO_HTML_URL = "https://html.duckduckgo.com/html/"
_DUCKDUCKGO_HOSTS = frozenset({"lite.duckduckgo.com", "html.duckduckgo.com"})
_MAX_SEARCH_HTML_BYTES = 2_000_000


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


class _DuckDuckGoHTMLParser(HTMLParser):
    """Collect (link, snippet) events from lite/html result markup.

    Lite markup: ``a.result-link`` + ``td.result-snippet``.
    HTML markup: ``a.result__a`` + ``a.result__snippet``.
    Everything else (ads chrome, ``result__url``, navigation) is ignored.
    """

    _LINK_CLASSES = frozenset({"result-link", "result__a"})
    _SNIPPET_CLASSES = frozenset({"result-snippet", "result__snippet"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        # Ordered events: ("link", href, title) | ("snippet", "", text)
        self.events: list[tuple[str, str, str]] = []
        self._capture: tuple[str, str, str] | None = None  # kind, tag, href
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._capture is not None:
            return  # nested markup inside a captured element: text only
        attr = {name: (value or "") for name, value in attrs}
        classes = frozenset(attr.get("class", "").split())
        if tag == "a" and classes & self._LINK_CLASSES:
            self._capture = ("link", tag, attr.get("href", ""))
            self._parts = []
        elif classes & self._SNIPPET_CLASSES:
            self._capture = ("snippet", tag, "")
            self._parts = []

    def handle_data(self, data: str) -> None:
        if self._capture is not None:
            self._parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if self._capture is None or tag != self._capture[1]:
            return
        kind, _tag, href = self._capture
        text = re.sub(r"\s+", " ", "".join(self._parts)).strip()
        self.events.append((kind, href, text))
        self._capture = None
        self._parts = []


def _unwrap_duckduckgo_url(href: str) -> str:
    """Resolve a result href to the real target URL (never fetched)."""
    href = href.strip()
    if href.startswith("//"):
        href = "https:" + href
    parsed = urlparse(href)
    host = (parsed.hostname or "").lower()
    if host.endswith("duckduckgo.com") and parsed.path.startswith("/l/"):
        targets = parse_qs(parsed.query).get("uddg") or []
        if targets:
            return targets[0].strip()
        return ""
    return href


def parse_duckduckgo_html(html: str, max_results: int) -> list[SearchResult]:
    """Parse lite/html markup into normalized results (deduped, capped)."""
    parser = _DuckDuckGoHTMLParser()
    parser.feed(html)
    parser.close()

    results: list[SearchResult] = []
    seen_urls: set[str] = set()
    pending: dict[str, str] | None = None

    def flush() -> None:
        if pending is None or len(results) >= max_results:
            return
        results.append(
            SearchResult(
                title=pending["title"][:500],
                url=pending["url"],
                snippet=pending.get("snippet", "")[:2000],
                source=_source_of(pending["url"]),
                published_at=None,
                rank=len(results) + 1,
            )
        )

    for kind, href, text in parser.events:
        if kind == "link":
            flush()
            pending = None
            url = _unwrap_duckduckgo_url(href)
            parsed = urlparse(url)
            if not text or parsed.scheme not in ("http", "https") or not parsed.hostname:
                continue
            if url in seen_urls:
                continue
            seen_urls.add(url)
            pending = {"title": text, "url": url}
        elif kind == "snippet" and pending is not None and "snippet" not in pending:
            pending["snippet"] = text
    flush()
    return results[:max_results]


class DuckDuckGoLiteSearchProvider:
    """No-key DuckDuckGo lite/html fallback (labelled duckduckgo-lite).

    Fixed hosts only; the query travels as a form/query parameter and
    result URLs are returned, never fetched. Redirects are followed
    manually only to the two allowlisted DuckDuckGo hosts over HTTPS.
    """

    name = "duckduckgo-lite"
    is_fake = False

    def __init__(
        self,
        *,
        timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._timeout = timeout_seconds
        self._transport = transport

    async def search(self, query: str, max_results: int) -> list[SearchResult]:
        headers = {
            "Accept": "text/html",
            "Accept-Language": "en",
            "User-Agent": "Mozilla/5.0 (compatible; OmnexaSearch/0.1)",
        }
        last_error: SearchProviderError | None = None
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(self._timeout),
            follow_redirects=False,
            trust_env=False,
            transport=self._transport,
            headers=headers,
        ) as client:
            # Lite first (its canonical form is a POST), html as fallback
            # when lite errors, is blocked, or yields nothing parseable.
            attempts = (
                ("POST", DUCKDUCKGO_LITE_URL, {"data": {"q": query}}),
                ("GET", DUCKDUCKGO_HTML_URL, {"params": {"q": query}}),
            )
            for method, url, kwargs in attempts:
                try:
                    response = await self._request(client, method, url, kwargs)
                except SearchTimeout:
                    raise  # do not double the wait on the fallback host
                except SearchProviderError as exc:
                    last_error = exc
                    continue
                if response.status_code != 200:
                    last_error = SearchProviderError(
                        message=(f"The web search provider returned HTTP {response.status_code}.")
                    )
                    continue
                if len(response.content) > _MAX_SEARCH_HTML_BYTES:
                    last_error = SearchProviderError()
                    continue
                html = response.text
                results = parse_duckduckgo_html(html, max_results)
                if results:
                    return results
                lowered = html.lower()
                if any(
                    marker in lowered for marker in ("anomaly", "captcha", "bots use duckduckgo")
                ):
                    last_error = SearchProviderError(
                        message="The web search provider blocked the request."
                    )
                    continue
                # Well-formed page with no results: try the other
                # endpoint once, then honestly return [].
                last_error = None
        if last_error is not None:
            raise last_error
        return []

    async def _request(
        self,
        client: httpx.AsyncClient,
        method: str,
        url: str,
        kwargs: dict[str, Any],
    ) -> httpx.Response:
        current_method, current_url, current_kwargs = method, url, kwargs
        for _ in range(3):
            try:
                response = await client.request(current_method, current_url, **current_kwargs)
            except httpx.TimeoutException as exc:
                raise SearchTimeout() from exc
            except httpx.HTTPError as exc:
                raise SearchProviderError() from exc
            if response.status_code not in (301, 302, 303, 307, 308):
                return response
            location = response.headers.get("location", "")
            target = urljoin(current_url, location)
            parsed = urlparse(target)
            if (
                parsed.scheme != "https"
                or (parsed.hostname or "").lower() not in _DUCKDUCKGO_HOSTS
                or parsed.username
                or parsed.password
                or parsed.port not in (None, 443)
            ):
                # Redirect off the fixed-host allowlist: refuse (SSRF-safe).
                raise SearchProviderError()
            current_method, current_url, current_kwargs = "GET", target, {}
        raise SearchProviderError()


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
    """Build the configured provider.

    - ``auto`` (default) / empty / ``brave``: Brave when
      ``SEARCH_API_KEY`` is set, otherwise the no-key DuckDuckGo
      lite/html fallback (``duckduckgo-lite``).
    - ``duckduckgo-lite`` / ``duckduckgo`` / ``ddg``: DuckDuckGo
      explicitly, even if a Brave key is present.
    - ``disabled`` / ``none`` / ``off``: not configured (503).
    - ``fake`` in production -> not configured (never fake in prod)
    - unknown provider name -> not configured (misconfiguration)
    """
    provider = settings.search_provider.strip().lower()
    is_production = settings.app_env.lower() == "production"
    if provider in ("disabled", "none", "off"):
        raise SearchNotConfigured(message="Web search is disabled (SEARCH_PROVIDER=disabled).")
    if provider in ("", "auto", "brave"):
        if settings.search_api_key.strip():
            return BraveSearchProvider(
                settings.search_api_key,
                timeout_seconds=settings.search_timeout_seconds,
                transport=transport,
            )
        return DuckDuckGoLiteSearchProvider(
            timeout_seconds=settings.search_timeout_seconds,
            transport=transport,
        )
    if provider in ("duckduckgo-lite", "duckduckgo", "ddg"):
        return DuckDuckGoLiteSearchProvider(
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
