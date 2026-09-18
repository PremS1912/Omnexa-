"""Outbound request safety primitives."""

import asyncio
import ipaddress
import socket
from collections import defaultdict, deque
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

import httpx

from omnexa.domains.integrations.exceptions import (
    CircuitOpen,
    ProviderError,
    ProviderRateLimited,
    ProviderTimeout,
)


def _is_blocked_address(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return bool(
        address.is_loopback
        or address.is_private
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
    )


def validate_destination(url: str, allowed_hosts: set[str] | None = None) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {'https'} or not parsed.hostname:
        raise ProviderError(
            code='integration.unsafe_url', message='Only HTTPS provider URLs are allowed'
        )
    host = parsed.hostname.lower().rstrip('.')
    if allowed_hosts is not None and host not in {
        item.lower().rstrip('.') for item in allowed_hosts
    }:
        raise ProviderError(code='integration.unsafe_url', message='Provider host is not allowed')
    try:
        addresses = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ProviderError(
            code='integration.dns_failure', message='Provider host could not be resolved'
        ) from exc
    if not addresses:
        raise ProviderError(
            code='integration.dns_failure', message='Provider host could not be resolved'
        )
    for family, _, _, _, sockaddr in addresses:
        if family not in {socket.AF_INET, socket.AF_INET6}:
            continue
        address = ipaddress.ip_address(sockaddr[0])
        if _is_blocked_address(address):
            raise ProviderError(
                code='integration.ssrf_blocked',
                message='Provider host resolves to a blocked address',
            )


class SafeHttpClient:
    def __init__(
        self,
        *,
        allowed_hosts: set[str],
        timeout: float = 10.0,
        max_response_bytes: int = 1024 * 1024,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.allowed_hosts = {host.lower().rstrip('.') for host in allowed_hosts}
        self.max_response_bytes = max_response_bytes
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(timeout),
            follow_redirects=False,
            headers={'User-Agent': 'OMNEXA-Integration-Worker/1.0'},
        )
        self._owns_client = client is None

    async def request(
        self,
        method: str,
        url: str,
        **kwargs: Any,
    ) -> httpx.Response:
        validate_destination(url, self.allowed_hosts)
        try:
            response = await self._client.request(
                method,
                url,
                follow_redirects=False,
                **kwargs,
            )
        except httpx.TimeoutException as exc:
            raise ProviderTimeout() from exc
        except httpx.RequestError as exc:
            raise ProviderError(
                code='integration.provider_unavailable', message='Provider request failed'
            ) from exc
        content = await response.aread()
        if len(content) > self.max_response_bytes:
            raise ProviderError(
                code='integration.response_too_large',
                message='Provider response exceeds the configured limit',
            )
        if response.is_redirect:
            raise ProviderError(
                code='integration.redirect_blocked', message='Provider redirects are not allowed'
            )
        return response

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()


class RateLimiter:
    def __init__(self, requests: int = 60, window_seconds: int = 60) -> None:
        self.requests = requests
        self.window_seconds = window_seconds
        self._events: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str, now: float | None = None) -> bool:
        current = now if now is not None else datetime.now(UTC).timestamp()
        events = self._events[key]
        while events and events[0] <= current - self.window_seconds:
            events.popleft()
        if len(events) >= self.requests:
            return False
        events.append(current)
        return True


class CircuitBreaker:
    def __init__(self, failure_threshold: int = 5, reset_seconds: int = 30) -> None:
        self.failure_threshold = failure_threshold
        self.reset_seconds = reset_seconds
        self._failures: dict[str, int] = defaultdict(int)
        self._opened_at: dict[str, datetime] = {}

    def before_call(self, key: str, now: datetime | None = None) -> None:
        current = now or datetime.now(UTC)
        opened_at = self._opened_at.get(key)
        if opened_at is None:
            return
        if current - opened_at >= timedelta(seconds=self.reset_seconds):
            self._failures[key] = 0
            self._opened_at.pop(key, None)
            return
        raise CircuitOpen()

    def record_success(self, key: str) -> None:
        self._failures[key] = 0
        self._opened_at.pop(key, None)

    def record_failure(self, key: str) -> None:
        self._failures[key] += 1
        if self._failures[key] >= self.failure_threshold:
            self._opened_at[key] = datetime.now(UTC)


class RetryPolicy:
    def __init__(
        self,
        max_attempts: int = 3,
        backoff_seconds: float = 0.25,
        sleep: Callable[[float], Any] = asyncio.sleep,
    ) -> None:
        self.max_attempts = max_attempts
        self.backoff_seconds = backoff_seconds
        self.sleep = sleep

    async def execute(self, operation: Callable[[], Any], retryable: bool = True) -> Any:
        last_error: Exception | None = None
        for attempt in range(self.max_attempts):
            try:
                return await operation()
            except (ProviderTimeout, ProviderRateLimited, ProviderError) as exc:
                last_error = exc
                if not retryable or attempt == self.max_attempts - 1:
                    raise
                await self.sleep(self.backoff_seconds * (2**attempt))
        raise ProviderError() from last_error
