"""SSRF-guarded fetching for website audits.

All network access goes through the SEO domain's ``SafeCrawlerClient``,
which provides the hard guarantees this domain must not re-implement
more weakly:

- only http/https, no embedded credentials, ports 80/443 only;
- the host is resolved and every answer is checked against
  private/loopback/link-local/reserved/CGNAT/metadata ranges;
- connections are pinned to the validated IPs (no DNS-rebinding
  TOCTOU between check and connect), TLS SNI stays the real host;
- every redirect hop is re-validated the same way;
- the body is streamed under a hard byte cap.

On top of that this module applies the audit-specific bounds:
10s timeout, 2MB cap, at most 3 redirects, and an
html/text/xml content-type allowlist. It fetches the homepage,
``/robots.txt`` and ``/sitemap.xml`` (falling back to a robots-declared
sitemap), then samples up to 10 same-host sitemap URLs.
"""

from __future__ import annotations

import asyncio
import html as html_lib
import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

import httpx

from omnexa.domains.audit.schemas import normalize_audit_url
from omnexa.domains.seo.client import (
    CrawlSecurityError,
    SafeCrawlerClient,
    validate_crawl_url,
)

TIMEOUT_SECONDS = 10.0
MAX_RESPONSE_BYTES = 2 * 1024 * 1024  # 2MB
MAX_REDIRECTS = 3
MAX_SITEMAP_PAGES = 10
MAX_CHILD_SITEMAPS = 3
_SAMPLE_CONCURRENCY = 5

_ALLOWED_CONTENT_TYPES = (
    "text/html",
    "application/xhtml+xml",
    "text/plain",
    "text/xml",
    "application/xml",
)

_LOC_RE = re.compile(r"<loc>\s*([^<]+?)\s*</loc>", re.IGNORECASE)
_ROBOTS_SITEMAP_RE = re.compile(r"^\s*sitemap:\s*(\S+)", re.IGNORECASE | re.MULTILINE)


class AuditFetchError(Exception):
    """A fetch that could not produce a usable page.

    ``blocked`` is True for SSRF/security rejections (the caller maps
    those to 422 and stores nothing); other failures (timeout,
    connection error, unsupported content type) become a ``failed``
    audit report instead.
    """

    def __init__(self, message: str, *, code: str = "audit.fetch_failed", blocked: bool = False):
        super().__init__(message)
        self.message = message
        self.code = code
        self.blocked = blocked


@dataclass
class FetchedPage:
    url: str
    final_url: str
    status_code: int
    content_type: str | None
    body: str
    response_time_ms: int
    size_bytes: int
    headers: dict[str, str] = field(default_factory=dict)
    truncated: bool = False
    redirect_count: int = 0

    @property
    def ok(self) -> bool:
        return 200 <= self.status_code < 400


@dataclass
class SiteSnapshot:
    """Everything fetched for one audit, before scoring."""

    requested_url: str
    homepage: FetchedPage | None = None
    # Set when the homepage could not be fetched (non-blocked failure).
    error: str | None = None
    robots: FetchedPage | None = None
    sitemap: FetchedPage | None = None
    sitemap_url_count: int = 0
    sampled: list[FetchedPage] = field(default_factory=list)
    skipped: list[dict[str, str]] = field(default_factory=list)


def _content_type_allowed(content_type: str | None) -> bool:
    if not content_type:
        # Some servers omit it; the body was still size-capped and is
        # only ever parsed as text, never executed.
        return True
    return content_type in _ALLOWED_CONTENT_TYPES or content_type.endswith("+xml")


def _same_host(url: str, host: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme in ("http", "https") and (parsed.hostname or "").lower() == host


def parse_sitemap_locs(body: str) -> list[str]:
    """All ``<loc>`` URLs in a sitemap / sitemap-index document."""
    return [html_lib.unescape(loc.strip()) for loc in _LOC_RE.findall(body)]


class AuditFetcher:
    """Fetches one site for auditing under strict SSRF/resource bounds.

    ``transport`` is a code-level test seam (``httpx.MockTransport``);
    it is never derived from user input. When a transport is injected,
    DNS validation is off unless ``validate_dns=True`` is passed
    explicitly (tests use that with a mocked resolver to prove
    hostname-to-private-IP blocking). In production neither is passed:
    DNS validation and IP pinning are on.
    """

    def __init__(
        self,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        validate_dns: bool | None = None,
        timeout_seconds: float = TIMEOUT_SECONDS,
        max_response_bytes: int = MAX_RESPONSE_BYTES,
        max_redirects: int = MAX_REDIRECTS,
        max_sitemap_pages: int = MAX_SITEMAP_PAGES,
    ) -> None:
        self.max_redirects = max_redirects
        self.max_sitemap_pages = max_sitemap_pages
        custom_client = (
            httpx.AsyncClient(
                transport=transport,
                follow_redirects=False,
                timeout=httpx.Timeout(timeout_seconds),
            )
            if transport is not None
            else None
        )
        self._client = SafeCrawlerClient(
            timeout_seconds=timeout_seconds,
            max_response_bytes=max_response_bytes,
            custom_client=custom_client,
            validate_dns=validate_dns,
        )

    async def fetch(self, url: str) -> FetchedPage:
        """Fetch one URL, following at most ``max_redirects`` hops.

        Raises :class:`AuditFetchError` for blocked URLs, transport
        failures, redirect overflow and disallowed content types.
        HTTP error statuses are returned as pages (a 404 robots.txt is
        a signal, not an exception).
        """
        # Typed, immediate rejection of the initial URL (scheme,
        # credentials, port, literal private/loopback/metadata IP).
        # DNS answers and every redirect hop are validated inside
        # SafeCrawlerClient, at connect time, against pinned IPs.
        try:
            validate_crawl_url(url, validate_dns=False)
        except CrawlSecurityError as exc:
            raise AuditFetchError(exc.message, code="audit.url_blocked", blocked=True) from exc

        result = await self._client.fetch(url, max_hops=self.max_redirects)

        if result.error and result.body is None:
            blocked = result.error.startswith("Security error:")
            message = result.error.removeprefix("Security error: ").strip()
            raise AuditFetchError(
                message,
                code="audit.url_blocked" if blocked else "audit.fetch_failed",
                blocked=blocked,
            )

        if not _content_type_allowed(result.content_type):
            raise AuditFetchError(
                f"Unsupported content type {result.content_type!r} at {result.final_url}; "
                "only HTML, text and XML pages can be audited.",
                code="audit.unsupported_content_type",
            )

        return FetchedPage(
            url=url,
            final_url=result.final_url,
            status_code=result.status_code,
            content_type=result.content_type,
            body=result.body or "",
            response_time_ms=result.response_time_ms,
            size_bytes=result.content_length,
            headers={k.lower(): v for k, v in result.headers.items()},
            # A capped body is still scorable; scoring reports it.
            truncated=bool(result.error and "exceeded maximum size" in result.error),
            redirect_count=len(result.redirect_chain),
        )

    async def _fetch_optional(self, url: str) -> FetchedPage | None:
        """Fetch a supporting resource; any failure means 'absent'."""
        try:
            return await self.fetch(url)
        except AuditFetchError:
            return None

    async def fetch_site(self, raw_url: str) -> SiteSnapshot:
        """Fetch homepage + robots + sitemap + a bounded page sample.

        A blocked homepage URL (including a redirect to a private
        address) raises :class:`AuditFetchError` with ``blocked=True``.
        Other homepage failures are returned in ``snapshot.error`` so
        the caller can still persist a ``failed`` report.
        """
        url = normalize_audit_url(raw_url)
        snapshot = SiteSnapshot(requested_url=url)

        try:
            snapshot.homepage = await self.fetch(url)
        except AuditFetchError as exc:
            if exc.blocked:
                raise
            snapshot.error = exc.message
            return snapshot

        homepage = snapshot.homepage
        if not homepage.ok:
            snapshot.error = f"Homepage returned HTTP {homepage.status_code}."
            return snapshot

        parsed = urlparse(homepage.final_url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        host = (parsed.hostname or "").lower()

        robots, sitemap = await asyncio.gather(
            self._fetch_optional(f"{origin}/robots.txt"),
            self._fetch_optional(f"{origin}/sitemap.xml"),
        )
        snapshot.robots = robots if robots is not None and robots.ok else None
        snapshot.sitemap = sitemap if sitemap is not None and sitemap.ok else None

        if snapshot.sitemap is None and snapshot.robots is not None:
            # Fall back to a robots-declared sitemap, same host only.
            for declared in _ROBOTS_SITEMAP_RE.findall(snapshot.robots.body):
                if _same_host(declared, host):
                    declared_page = await self._fetch_optional(declared)
                    if declared_page is not None and declared_page.ok:
                        snapshot.sitemap = declared_page
                    break

        if snapshot.sitemap is None:
            return snapshot

        locs = parse_sitemap_locs(snapshot.sitemap.body)
        snapshot.sitemap_url_count = len(locs)
        page_urls = [loc for loc in locs if not urlparse(loc).path.lower().endswith(".xml")]

        if len(page_urls) < self.max_sitemap_pages:
            # Sitemap index: expand a bounded number of child sitemaps.
            child_sitemaps = [
                loc
                for loc in locs
                if urlparse(loc).path.lower().endswith(".xml") and _same_host(loc, host)
            ][:MAX_CHILD_SITEMAPS]
            for child_url in child_sitemaps:
                child = await self._fetch_optional(child_url)
                if child is not None and child.ok:
                    child_locs = parse_sitemap_locs(child.body)
                    snapshot.sitemap_url_count += len(child_locs)
                    page_urls.extend(
                        loc for loc in child_locs if not urlparse(loc).path.lower().endswith(".xml")
                    )
                if len(page_urls) >= self.max_sitemap_pages:
                    break

        # Same-host only, de-duplicated, homepage excluded, hard cap.
        seen = {homepage.final_url, url}
        sample_urls: list[str] = []
        for loc in page_urls:
            if loc in seen or not _same_host(loc, host):
                continue
            seen.add(loc)
            sample_urls.append(loc)
            if len(sample_urls) >= self.max_sitemap_pages:
                break

        semaphore = asyncio.Semaphore(_SAMPLE_CONCURRENCY)

        async def _sample(sample_url: str) -> FetchedPage | None:
            async with semaphore:
                try:
                    page = await self.fetch(sample_url)
                except AuditFetchError as exc:
                    # e.g. a sampled page redirecting to a private
                    # address: skip that page, never fail the audit.
                    snapshot.skipped.append({"url": sample_url, "reason": exc.message})
                    return None
            if not page.ok:
                snapshot.skipped.append({"url": sample_url, "reason": f"HTTP {page.status_code}"})
                return None
            return page

        sampled = await asyncio.gather(*(_sample(u) for u in sample_urls))
        snapshot.sampled = [page for page in sampled if page is not None]
        return snapshot
