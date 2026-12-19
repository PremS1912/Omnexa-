"""Secure outbound HTTP and execution controls."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import ipaddress
import secrets
import socket
import time
from collections import defaultdict, deque
from collections.abc import Callable
from typing import Any, cast
from urllib.parse import urlparse

import httpx

from omnexa.core.config import settings
from omnexa.domains.integrations.exceptions import (
    CircuitOpen,
    ProviderError,
    ProviderPayloadTooLarge,
    ProviderRateLimited,
    ProviderTimeout,
)

DEFAULT_REDIRECT_ALLOWLISTS: dict[str, frozenset[str]] = {
    "github": frozenset({"github.com", "githubusercontent.com"}),
    "slack": frozenset({"slack.com"}),
    "salesforce": frozenset({"salesforce.com", "force.com", "*.salesforce.com", "*.force.com"}),
    "certinia": frozenset({"salesforce.com", "force.com", "*.salesforce.com", "*.force.com"}),
    "google_search_console": frozenset(
        {
            "accounts.google.com",
            "oauth2.googleapis.com",
            "searchconsole.googleapis.com",
            "www.googleapis.com",
            "googleapis.com",
        }
    ),
    "google_analytics": frozenset(
        {
            "accounts.google.com",
            "oauth2.googleapis.com",
            "analyticsdata.googleapis.com",
            "analyticsadmin.googleapis.com",
            "www.googleapis.com",
            "googleapis.com",
        }
    ),
}


def _normalize_host(host: str) -> str:
    try:
        return host.lower().rstrip(".").encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise ProviderError(
            code="integration.unsafe_url", message="Provider host is invalid"
        ) from exc


def _host_matches_allowed(host: str, allowed_hosts: set[str] | frozenset[str]) -> bool:
    normalized_host = _normalize_host(host)
    for pattern in allowed_hosts:
        clean_pattern = pattern.lstrip("*.")
        try:
            normalized_pattern = _normalize_host(clean_pattern)
        except ProviderError:
            continue
        if pattern.startswith(("*.", ".")):
            if normalized_host == normalized_pattern or normalized_host.endswith(
                "." + normalized_pattern
            ):
                return True
        elif normalized_host == normalized_pattern:
            return True
    return False


def _is_blocked_address(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return bool(
        address.is_loopback
        or address.is_private
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
        or not address.is_global
    )


def _resolve_public_addresses(hostname: str, port: int) -> list[str]:
    try:
        infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ProviderError(
            code="integration.dns_failure", message="Provider hostname could not be resolved"
        ) from exc
    addresses: list[str] = []
    for family, _, _, _, sockaddr in infos:
        if family not in {socket.AF_INET, socket.AF_INET6}:
            continue
        address = ipaddress.ip_address(sockaddr[0])
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
            address = address.ipv4_mapped
        if _is_blocked_address(address):
            raise ProviderError(
                code="integration.ssrf_blocked",
                message="Provider host resolves to a blocked address",
            )
        addresses.append(str(address))
    if not addresses:
        raise ProviderError(
            code="integration.dns_failure", message="Provider hostname could not be resolved"
        )
    return addresses


def _parse_provider_url(url: str) -> tuple[str, str, int]:
    try:
        parsed = urlparse(url)
        port = parsed.port
    except ValueError as exc:
        raise ProviderError(
            code="integration.unsafe_url", message="Provider URL is invalid"
        ) from exc
    if parsed.scheme != "https" or not parsed.hostname:
        raise ProviderError(
            code="integration.unsafe_url", message="Only HTTPS provider URLs are allowed"
        )
    if parsed.username or parsed.password or parsed.fragment:
        raise ProviderError(code="integration.unsafe_url", message="Provider URL is invalid")
    if port not in {None, 443}:
        raise ProviderError(code="integration.unsafe_url", message="Provider URL port is invalid")
    host = _normalize_host(parsed.hostname)
    return host, parsed.path or "/", port or 443


def validate_provider_url(url: str, allowed_hosts: set[str] | frozenset[str]) -> None:
    host, _, port = _parse_provider_url(url)
    if not _host_matches_allowed(host, allowed_hosts):
        raise ProviderError(code="integration.unsafe_url", message="Provider host is not allowed")
    _resolve_public_addresses(host, port)


def validate_destination(url: str, allowed_hosts: set[str] | frozenset[str] | None = None) -> None:
    if allowed_hosts is None:
        host, _, port = _parse_provider_url(url)
        _resolve_public_addresses(host, port)
        return
    validate_provider_url(url, allowed_hosts)


def generate_pkce_pair() -> tuple[str, str]:
    code_verifier = secrets.token_urlsafe(32)
    code_challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode()).digest())
        .decode()
        .rstrip("=")
    )
    return code_verifier, code_challenge


class PinnedDNSBackend:
    def __init__(self, allowed_hosts: set[str] | frozenset[str]) -> None:
        self.allowed_hosts = set(allowed_hosts)
        self._backend: Any = None

    async def _get_backend(self) -> Any:
        if self._backend is None:
            from httpcore._backends.auto import AutoBackend

            self._backend = AutoBackend()
        return self._backend

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Any = None,
    ) -> Any:
        normalized_host = _normalize_host(str(host))
        if not _host_matches_allowed(normalized_host, self.allowed_hosts):
            raise ProviderError(
                code="integration.unsafe_url", message="Provider host is not allowed"
            )
        addresses = _resolve_public_addresses(normalized_host, port)
        backend = await self._get_backend()
        last_error: Exception | None = None
        for address in addresses:
            try:
                return await backend.connect_tcp(
                    address,
                    port,
                    timeout=timeout,
                    local_address=local_address,
                    socket_options=socket_options,
                )
            except Exception as exc:  # pragma: no cover - depends on resolver/network state
                last_error = exc
        if last_error is not None:
            raise ProviderError(
                code="integration.provider_unavailable", message="Provider host is unavailable"
            ) from last_error
        raise ProviderError(
            code="integration.dns_failure", message="Provider hostname could not be resolved"
        )

    async def connect_unix_socket(
        self,
        path: str,
        timeout: float | None = None,
        socket_options: Any = None,
    ) -> Any:
        backend = await self._get_backend()
        return await backend.connect_unix_socket(
            path, timeout=timeout, socket_options=socket_options
        )

    async def sleep(self, seconds: float) -> None:
        backend = await self._get_backend()
        await backend.sleep(seconds)


class PinnedAsyncHTTPTransport(httpx.AsyncHTTPTransport):
    def __init__(self, allowed_hosts: set[str], **kwargs: Any) -> None:
        super().__init__(trust_env=False, **kwargs)
        pool = getattr(self, "_pool", None)
        if pool is not None:
            pool._network_backend = PinnedDNSBackend(allowed_hosts)


class SafeHttpClient:
    def __init__(
        self,
        allowed_hosts: set[str],
        *,
        timeout: float | None = None,
        max_response_bytes: int | None = None,
        client: httpx.AsyncClient | None = None,
        redirect_allowlist: set[str] | None = None,
        integration_key: str | None = None,
    ) -> None:
        self.allowed_hosts = {host.lower() for host in allowed_hosts}
        if redirect_allowlist is not None:
            self.redirect_allowlist = {host.lower() for host in redirect_allowlist}
        elif integration_key is not None:
            self.redirect_allowlist = {
                h.lower() for h in DEFAULT_REDIRECT_ALLOWLISTS.get(integration_key, set())
            }
        else:
            self.redirect_allowlist = set()
        self.timeout = timeout or settings.integration_http_timeout_seconds
        self.max_response_bytes = max_response_bytes or settings.integration_max_response_bytes
        transport = PinnedAsyncHTTPTransport(allowed_hosts=self.allowed_hosts)
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(self.timeout),
            follow_redirects=False,
            headers={"User-Agent": "OMNEXA-Integration-Worker/0.1"},
            transport=transport,
            trust_env=False,
        )

    async def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json: Any = None,
        data: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> httpx.Response:
        validate_provider_url(url, self.allowed_hosts)
        if json is not None:
            serialized = str(json)
            if len(serialized.encode()) > settings.integration_max_request_bytes:
                raise ProviderPayloadTooLarge()
        if data is not None:
            serialized = str(data)
            if len(serialized.encode()) > settings.integration_max_request_bytes:
                raise ProviderPayloadTooLarge()
        try:
            response = await self._client.request(
                method,
                url,
                headers=headers,
                json=json,
                data=data,
                params=params,
            )
        except ProviderError:
            raise
        except httpx.TimeoutException as exc:
            raise ProviderTimeout() from exc
        except httpx.HTTPError as exc:
            raise ProviderError(message="Provider request failed") from exc
        if len(response.content) > self.max_response_bytes:
            raise ProviderPayloadTooLarge()
        if response.is_redirect:
            location = response.headers.get("location", "")
            if not self._is_allowed_redirect(location):
                raise ProviderError(
                    code="integration.redirect_blocked",
                    message="Provider redirect is not allowed",
                )
        return response

    def _is_allowed_redirect(self, location: str) -> bool:
        if not location:
            return False
        try:
            parsed = urlparse(location)
        except ValueError:
            return False
        if parsed.scheme not in {"https"} or not parsed.hostname:
            return False
        if parsed.username or parsed.password or parsed.fragment:
            return False
        if parsed.port not in {None, 443}:
            return False
        try:
            host = _normalize_host(parsed.hostname)
        except ProviderError:
            return False
        return _host_matches_allowed(host, self.redirect_allowlist)

    async def aclose(self) -> None:
        await self._client.aclose()


class RateLimiter:
    def __init__(self, requests: int, window_seconds: float) -> None:
        self.requests = requests
        self.window_seconds = window_seconds
        self._events: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        events = self._events[key]
        while events and now - events[0] >= self.window_seconds:
            events.popleft()
        if len(events) >= self.requests:
            raise ProviderRateLimited()
        events.append(now)


class CircuitBreaker:
    def __init__(self, failure_threshold: int, reset_seconds: float) -> None:
        self.failure_threshold = failure_threshold
        self.reset_seconds = reset_seconds
        self._failures: dict[str, int] = defaultdict(int)
        self._opened_at: dict[str, float] = {}

    def before_call(self, key: str) -> None:
        opened_at = self._opened_at.get(key)
        if opened_at is None:
            return
        if time.monotonic() - opened_at >= self.reset_seconds:
            self._opened_at.pop(key, None)
            self._failures.pop(key, None)
            return
        raise CircuitOpen()

    def record_success(self, key: str) -> None:
        self._failures.pop(key, None)
        self._opened_at.pop(key, None)

    def record_failure(self, key: str) -> None:
        self._failures[key] += 1
        if self._failures[key] >= self.failure_threshold:
            self._opened_at[key] = time.monotonic()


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


class IntegrationExecutor:
    def __init__(
        self,
        registry: Any,
        rate_limiter: RateLimiter | None = None,
        circuit_breaker: CircuitBreaker | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.registry = registry
        self.rate_limiter = rate_limiter or RateLimiter(
            settings.integration_rate_limit_requests,
            settings.integration_rate_limit_window_seconds,
        )
        self.circuit_breaker = circuit_breaker or CircuitBreaker(
            settings.integration_circuit_failure_threshold,
            settings.integration_circuit_reset_seconds,
        )
        self.clock = clock

    async def execute(
        self,
        integration_key: str,
        connection_id: str,
        action_key: str,
        arguments: dict[str, Any],
        credentials: dict[str, Any],
        *,
        cancel_event: asyncio.Event | None = None,
    ) -> dict[str, Any]:
        action = self.registry.get_action(integration_key, action_key)
        if cancel_event is not None and cancel_event.is_set():
            raise asyncio.CancelledError
        key = f"{integration_key}:{connection_id}:{action_key}"
        self.rate_limiter.check(key)
        self.circuit_breaker.before_call(key)
        operation = asyncio.create_task(
            self.registry.get_adapter(integration_key).execute(
                connection_id,
                action_key,
                arguments,
                credentials,
            ),
        )
        cancel_waiter = None
        if cancel_event is not None:
            cancel_waiter = asyncio.create_task(cancel_event.wait())
        try:
            if cancel_waiter is None:
                result = cast(
                    dict[str, Any],
                    await asyncio.wait_for(operation, timeout=action.timeout_seconds),
                )
            else:
                done, _ = await asyncio.wait(
                    {operation, cancel_waiter},
                    timeout=action.timeout_seconds,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if not done:
                    operation.cancel()
                    await asyncio.gather(operation, return_exceptions=True)
                    raise TimeoutError
                if cancel_waiter in done:
                    operation.cancel()
                    await asyncio.gather(operation, return_exceptions=True)
                    raise asyncio.CancelledError
                result = cast(dict[str, Any], operation.result())
        except TimeoutError as exc:
            self.circuit_breaker.record_failure(key)
            raise ProviderTimeout() from exc
        except asyncio.CancelledError:
            raise
        except ProviderRateLimited:
            self.circuit_breaker.record_failure(key)
            raise
        except ProviderError:
            self.circuit_breaker.record_failure(key)
            raise
        except Exception as exc:
            self.circuit_breaker.record_failure(key)
            original_code = getattr(exc, "code", None)
            if original_code and isinstance(exc, ProviderError):
                raise
            if original_code:
                raise ProviderError(code=original_code, message=str(exc)) from exc
            raise ProviderError(message="Integration action failed") from exc
        finally:
            if cancel_waiter is not None:
                cancel_waiter.cancel()
                await asyncio.gather(cancel_waiter, return_exceptions=True)
        self.circuit_breaker.record_success(key)
        return result
