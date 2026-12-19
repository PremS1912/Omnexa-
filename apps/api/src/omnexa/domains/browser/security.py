"""SSRF / allowlist protection for browser navigation (Phase 15).

Reuses the integrations executor's public-address resolution: the host is
resolved *after* DNS and every resolved address must be globally routable,
which blocks loopback, private, link-local (incl. cloud metadata),
multicast and reserved targets and defeats DNS-rebinding to them at
validation time. Chromium resolves DNS again inside the runner, so the
runner additionally aborts any request whose host is outside the session
allowlist; deployments should still restrict runner egress at the network
layer (ADR-0022).
"""

from __future__ import annotations

import ipaddress
from collections.abc import Callable
from urllib.parse import urlparse

from omnexa.domains.browser.exceptions import BrowserUrlBlocked, BrowserValidationFailed
from omnexa.domains.integrations.exceptions import ProviderError
from omnexa.domains.integrations.executor import (
    _host_matches_allowed,
    _is_blocked_address,
    _normalize_host,
    _resolve_public_addresses,
)

Resolver = Callable[[str, int], list[str]]

# Public re-export of the integrations executor resolver (SSRF-checked).
resolve_public_addresses: Resolver = _resolve_public_addresses

_ALLOWED_PORTS = {80, 443}
_MAX_URL_LENGTH = 2048
_MAX_HOST_PATTERN_LENGTH = 253


def normalize_allowed_hosts(hosts: list[str]) -> list[str]:
    """Validate and normalise session allowlist patterns (exact or ``*.domain``)."""
    normalized: list[str] = []
    for raw in hosts:
        pattern = raw.strip().lower()
        if not pattern or len(pattern) > _MAX_HOST_PATTERN_LENGTH:
            raise BrowserValidationFailed(message=f"Invalid allowed host: {raw!r}")
        if "://" in pattern or "/" in pattern or ":" in pattern or "@" in pattern:
            raise BrowserValidationFailed(
                message="Allowed hosts must be hostnames, optionally prefixed with '*.'"
            )
        wildcard = pattern.startswith("*.")
        bare = pattern[2:] if wildcard else pattern
        try:
            address = ipaddress.ip_address(bare)
        except ValueError:
            address = None
        if address is not None and _is_blocked_address(address):
            raise BrowserValidationFailed(
                message="Allowed hosts must not be private, loopback or link-local addresses"
            )
        try:
            bare = _normalize_host(bare)
        except ProviderError as exc:
            raise BrowserValidationFailed(message=f"Invalid allowed host: {raw!r}") from exc
        if "." not in bare and address is None:
            raise BrowserValidationFailed(message="Allowed hosts must be fully-qualified hostnames")
        normalized.append(f"*.{bare}" if wildcard else bare)
    return sorted(set(normalized))


def host_is_allowed(host: str, allowed_hosts: list[str]) -> bool:
    return bool(allowed_hosts) and _host_matches_allowed(host, set(allowed_hosts))


def validate_browser_url(
    url: str,
    allowed_hosts: list[str],
    *,
    resolver: Resolver = resolve_public_addresses,
) -> str:
    """Return the normalised host, or raise ``BrowserUrlBlocked``.

    Fail-closed: an empty allowlist blocks every navigation.
    """
    if not url or len(url) > _MAX_URL_LENGTH:
        raise BrowserUrlBlocked(message="Browser URL is missing or too long")
    try:
        parsed = urlparse(url)
        port = parsed.port
    except ValueError as exc:
        raise BrowserUrlBlocked(message="Browser URL is invalid") from exc
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise BrowserUrlBlocked(message="Only http(s) browser URLs are allowed")
    if parsed.username or parsed.password:
        raise BrowserUrlBlocked(message="Browser URLs must not embed credentials")
    effective_port = port or (443 if parsed.scheme == "https" else 80)
    if effective_port not in _ALLOWED_PORTS:
        raise BrowserUrlBlocked(message="Browser URL port is not allowed")
    try:
        host = _normalize_host(parsed.hostname)
    except ProviderError as exc:
        raise BrowserUrlBlocked(message="Browser URL host is invalid") from exc
    # Literal IPs are checked directly; DNS names are checked after resolution.
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None and _is_blocked_address(literal):
        raise BrowserUrlBlocked(
            message="Browser URL resolves to a blocked (non-public) address",
            reason="ssrf_blocked",
        )
    if not host_is_allowed(host, allowed_hosts):
        raise BrowserUrlBlocked(
            message="Browser URL host is not in the session allowlist",
            reason="host_not_allowlisted",
        )
    try:
        addresses = resolver(host, effective_port)
    except ProviderError as exc:
        raise BrowserUrlBlocked(
            message="Browser URL host does not resolve to a public address",
            reason="ssrf_blocked",
        ) from exc
    for raw_address in addresses:
        try:
            address = ipaddress.ip_address(raw_address)
        except ValueError:
            continue
        if _is_blocked_address(address):
            raise BrowserUrlBlocked(
                message="Browser URL host does not resolve to a public address",
                reason="ssrf_blocked",
            )
    if not addresses:
        raise BrowserUrlBlocked(
            message="Browser URL host does not resolve to a public address",
            reason="ssrf_blocked",
        )
    return host
