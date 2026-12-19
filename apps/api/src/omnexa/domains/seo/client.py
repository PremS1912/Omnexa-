"""Safe HTTP client and SSRF protection for SEO crawling."""

from __future__ import annotations

import ipaddress
import socket
import time
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse

import httpx

BLOCKED_IP_NETWORKS = [
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.0.0.0/24"),
    ipaddress.ip_network("192.0.2.0/24"),
    ipaddress.ip_network("192.88.99.0/24"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("198.18.0.0/15"),
    ipaddress.ip_network("198.51.100.0/24"),
    ipaddress.ip_network("203.0.113.0/24"),
    ipaddress.ip_network("224.0.0.0/4"),
    ipaddress.ip_network("240.0.0.0/4"),
    ipaddress.ip_network("255.255.255.255/32"),
    ipaddress.ip_network("::/128"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("ff00::/8"),
]

DEFAULT_USER_AGENT = "OmnexaBot/1.0 (+https://omnexa.ai/bot; bot@omnexa.ai)"
DEFAULT_MAX_RESPONSE_BYTES = 5 * 1024 * 1024  # 5 MB
DEFAULT_TIMEOUT_SECONDS = 15.0


class CrawlSecurityError(Exception):
    """Raised when a crawl URL violates SSRF or security constraints."""

    def __init__(self, message: str, code: str = "seo.ssrf_blocked") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


@dataclass
class RedirectHop:
    url: str
    status_code: int
    headers: dict[str, str] = field(default_factory=dict)


@dataclass
class FetchResult:
    url: str
    final_url: str
    status_code: int
    headers: dict[str, str] = field(default_factory=dict)
    body: str | None = None
    content_type: str | None = None
    content_length: int = 0
    response_time_ms: int = 0
    redirect_chain: list[RedirectHop] = field(default_factory=list)
    error: str | None = None
    etag: str | None = None
    last_modified: str | None = None
    x_robots_tag: str | None = None
    is_timeout: bool = False


def is_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Check if an IP address belongs to any blocked/private/link-local/multicast range."""
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return any(ip in net for net in BLOCKED_IP_NETWORKS)


def resolve_and_validate_host(host: str, port: int = 443) -> list[str]:
    """Resolve host and ensure all returned IP addresses are public and safe."""
    cleaned_host = host.strip("[]").lower()
    if cleaned_host == "localhost" or cleaned_host.endswith(".localhost"):
        raise CrawlSecurityError(
            f"Host {host} is a loopback address",
            code="seo.loopback_blocked",
        )

    try:
        ip = ipaddress.ip_address(cleaned_host)
        if is_blocked_ip(ip):
            raise CrawlSecurityError(
                f"Host {host} is a private or loopback IP address",
                code="seo.private_ip_blocked",
            )
        return [str(ip)]
    except ValueError:
        pass

    try:
        addrinfo = socket.getaddrinfo(cleaned_host, port, proto=socket.IPPROTO_TCP)
    except OSError as exc:
        raise CrawlSecurityError(
            f"Failed to resolve hostname {host}",
            code="seo.dns_resolution_failed",
        ) from exc

    resolved_ips: list[str] = []
    for family, _, _, _, sockaddr in addrinfo:
        if family not in (socket.AF_INET, socket.AF_INET6):
            continue
        ip_str = str(sockaddr[0])
        ip_obj = ipaddress.ip_address(ip_str)
        if is_blocked_ip(ip_obj):
            raise CrawlSecurityError(
                f"Host {host} resolves to blocked private address {ip_str}",
                code="seo.ssrf_blocked",
            )
        resolved_ips.append(ip_str)

    if not resolved_ips:
        raise CrawlSecurityError(
            f"No valid IP addresses found for hostname {host}",
            code="seo.dns_resolution_failed",
        )
    return resolved_ips


def validate_crawl_url(
    url: str,
    allowed_domains: set[str] | None = None,
    *,
    validate_dns: bool = False,
) -> tuple[str, str, int]:
    """Validate a URL for crawling, ensuring valid scheme, host, and allowed domain."""
    try:
        parsed = urlparse(url)
    except Exception as exc:
        raise CrawlSecurityError(f"Invalid crawl URL: {url}", code="seo.invalid_url") from exc

    if parsed.scheme not in ("http", "https"):
        raise CrawlSecurityError(
            f"Unsupported URL scheme: {parsed.scheme}. Only HTTP and HTTPS are permitted.",
            code="seo.unsupported_scheme",
        )

    if parsed.username or parsed.password:
        raise CrawlSecurityError(
            "URLs with embedded credentials are not permitted",
            code="seo.embedded_credentials_blocked",
        )

    if not parsed.hostname:
        raise CrawlSecurityError(f"Missing hostname in URL: {url}", code="seo.missing_hostname")

    host = parsed.hostname.lower()
    port = parsed.port or (443 if parsed.scheme == "https" else 80)

    if port < 1 or port > 65535:
        raise CrawlSecurityError(f"Invalid port: {port}", code="seo.invalid_port")
    if port not in (80, 443, 8080, 8443, 3000, 5000, 8000, 8888):
        raise CrawlSecurityError(
            f"Port {port} is not permitted for crawling",
            code="seo.disallowed_port",
        )

    cleaned_host = host.strip("[]").lower()
    if cleaned_host == "localhost" or cleaned_host.endswith(".localhost"):
        raise CrawlSecurityError(
            f"Host {host} is a loopback address",
            code="seo.loopback_blocked",
        )

    try:
        ip = ipaddress.ip_address(cleaned_host)
        if is_blocked_ip(ip):
            raise CrawlSecurityError(
                f"Host {host} is a private or loopback IP address",
                code="seo.private_ip_blocked",
            )
    except ValueError:
        pass

    if allowed_domains is not None:
        matched = False
        for allowed in allowed_domains:
            if host == allowed or host.endswith("." + allowed):
                matched = True
                break
        if not matched:
            raise CrawlSecurityError(
                f"Host {host} is not in allowed domains list",
                code="seo.domain_not_allowed",
            )

    if validate_dns:
        resolve_and_validate_host(host, port)

    return parsed.scheme, host, port


class SafeCrawlerClient:
    """Safe HTTP client with SSRF protection, redirect tracking, and resource bounds."""

    def __init__(
        self,
        *,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
        allowed_domains: set[str] | None = None,
        custom_client: httpx.AsyncClient | None = None,
        validate_dns: bool = False,
    ) -> None:
        self.user_agent = user_agent
        self.timeout_seconds = timeout_seconds
        self.max_response_bytes = max_response_bytes
        self.allowed_domains = {d.lower() for d in allowed_domains} if allowed_domains else None
        self._custom_client = custom_client
        self.validate_dns = validate_dns

    async def fetch(
        self,
        url: str,
        *,
        max_hops: int = 5,
        conditional_etag: str | None = None,
        conditional_since: str | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> FetchResult:
        """Fetch a page safely with redirect hop SSRF validation and response size bounds."""
        current_url = url
        redirect_chain: list[RedirectHop] = []
        visited_in_chain: set[str] = {current_url}

        start_time = time.perf_counter()

        for hop_index in range(max_hops + 1):
            try:
                validate_crawl_url(
                    current_url,
                    self.allowed_domains,
                    validate_dns=self.validate_dns,
                )
            except CrawlSecurityError as sec_err:
                duration_ms = int((time.perf_counter() - start_time) * 1000)
                return FetchResult(
                    url=url,
                    final_url=current_url,
                    status_code=0,
                    response_time_ms=duration_ms,
                    redirect_chain=redirect_chain,
                    error=f"Security error: {sec_err.message}",
                )

            headers = {
                "User-Agent": self.user_agent,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
            }
            if extra_headers:
                headers.update(extra_headers)
            if hop_index == 0:
                if conditional_etag:
                    headers["If-None-Match"] = conditional_etag
                if conditional_since:
                    headers["If-Modified-Since"] = conditional_since

            try:
                if self._custom_client is not None:
                    response = await self._custom_client.get(current_url, headers=headers)
                else:
                    async with httpx.AsyncClient(
                        follow_redirects=False,
                        timeout=httpx.Timeout(self.timeout_seconds),
                        verify=True,
                        trust_env=False,
                    ) as client:
                        response = await client.get(current_url, headers=headers)
            except httpx.TimeoutException:
                duration_ms = int((time.perf_counter() - start_time) * 1000)
                return FetchResult(
                    url=url,
                    final_url=current_url,
                    status_code=0,
                    response_time_ms=duration_ms,
                    redirect_chain=redirect_chain,
                    error="Request timed out",
                    is_timeout=True,
                )
            except Exception as exc:
                duration_ms = int((time.perf_counter() - start_time) * 1000)
                return FetchResult(
                    url=url,
                    final_url=current_url,
                    status_code=0,
                    response_time_ms=duration_ms,
                    redirect_chain=redirect_chain,
                    error=f"Connection error: {type(exc).__name__}",
                )

            status_code = response.status_code

            if status_code in (301, 302, 303, 307, 308):
                redirect_chain.append(RedirectHop(url=current_url, status_code=status_code))
                location = response.headers.get("Location")
                if not location:
                    break
                next_url = urljoin(current_url, location)
                if next_url in visited_in_chain:
                    duration_ms = int((time.perf_counter() - start_time) * 1000)
                    return FetchResult(
                        url=url,
                        final_url=next_url,
                        status_code=status_code,
                        response_time_ms=duration_ms,
                        redirect_chain=redirect_chain,
                        error="Redirect loop detected",
                    )
                visited_in_chain.add(next_url)
                current_url = next_url
                continue

            duration_ms = int((time.perf_counter() - start_time) * 1000)
            content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
            etag = response.headers.get("etag")
            last_modified = response.headers.get("last-modified")
            x_robots = response.headers.get("x-robots-tag")

            raw_bytes = response.content
            if len(raw_bytes) > self.max_response_bytes:
                body_text = raw_bytes[: self.max_response_bytes].decode("utf-8", errors="replace")
                error_msg = f"Response exceeded maximum size of {self.max_response_bytes} bytes"
            else:
                body_text = response.text
                error_msg = None

            return FetchResult(
                url=url,
                final_url=current_url,
                status_code=status_code,
                headers=dict(response.headers),
                body=body_text,
                content_type=content_type,
                content_length=len(raw_bytes),
                response_time_ms=duration_ms,
                redirect_chain=redirect_chain,
                error=error_msg,
                etag=etag,
                last_modified=last_modified,
                x_robots_tag=x_robots,
            )

        duration_ms = int((time.perf_counter() - start_time) * 1000)
        return FetchResult(
            url=url,
            final_url=current_url,
            status_code=310,
            response_time_ms=duration_ms,
            redirect_chain=redirect_chain,
            error=f"Too many redirects (exceeded limit of {max_hops})",
        )
