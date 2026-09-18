"""Secure outbound HTTP and execution controls."""

import asyncio
import ipaddress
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


def _is_public_address(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    return ip.is_global and not ip.is_private and not ip.is_loopback and not ip.is_link_local


def _resolve_public_addresses(hostname: str) -> None:
    try:
        infos = socket.getaddrinfo(hostname, None, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ProviderError(message='Provider hostname could not be resolved') from exc
    addresses = {str(info[4][0]) for info in infos}
    if not addresses or not all(_is_public_address(address) for address in addresses):
        raise ProviderError(message='Provider hostname resolves to a blocked address')


def validate_provider_url(url: str, allowed_hosts: set[str]) -> None:
    parsed = urlparse(url)
    if parsed.scheme != 'https' or not parsed.hostname:
        raise ProviderError(message='Integration requests require HTTPS URLs')
    host = parsed.hostname.lower()
    if host not in allowed_hosts:
        raise ProviderError(message='Integration request host is not allowed')
    _resolve_public_addresses(host)


class SafeHttpClient:
    def __init__(
        self,
        allowed_hosts: set[str],
        *,
        timeout: float | None = None,
        max_response_bytes: int | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.allowed_hosts = {host.lower() for host in allowed_hosts}
        self.timeout = timeout or settings.integration_http_timeout_seconds
        self.max_response_bytes = max_response_bytes or settings.integration_max_response_bytes
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(self.timeout),
            follow_redirects=False,
            headers={'User-Agent': 'OMNEXA-Integration-Worker/0.1'},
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
        except httpx.TimeoutException as exc:
            raise ProviderTimeout() from exc
        except httpx.HTTPError as exc:
            raise ProviderError(message='Provider request failed') from exc
        if len(response.content) > self.max_response_bytes:
            raise ProviderPayloadTooLarge()
        if response.is_redirect:
            raise ProviderError(message='Provider redirect is not allowed')
        return response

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
        key = f'{integration_key}:{connection_id}:{action_key}'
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
            raise ProviderError(message='Integration action failed') from exc
        finally:
            if cancel_waiter is not None:
                cancel_waiter.cancel()
                await asyncio.gather(cancel_waiter, return_exceptions=True)
        self.circuit_breaker.record_success(key)
        return result
