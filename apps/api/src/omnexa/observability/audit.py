"""Structured audit events (Phase 28).

One helper for security-relevant events (login success/failure/lockout,
token refresh/revocation, admin actions) so they land in the structured
log stream in a consistent shape with the correlation id attached by
the logging pipeline. Metadata keys that look like secrets are
redacted before logging — audit must never become a credential leak.
Returns the emitted event dict (tests assert on it directly).
"""

from __future__ import annotations

from typing import Any
from uuid import UUID


def _logger() -> Any:
    from omnexa.core.logging import get_logger

    return get_logger("audit")


_SENSITIVE_MARKERS = (
    "password",
    "token",
    "secret",
    "api_key",
    "apikey",
    "authorization",
    "cookie",
    "credential",
)


def _redact(metadata: dict[str, Any]) -> dict[str, Any]:
    redacted: dict[str, Any] = {}
    for key, value in metadata.items():
        lowered = key.lower()
        if any(marker in lowered for marker in _SENSITIVE_MARKERS):
            redacted[key] = "[redacted]"
        elif isinstance(value, dict):
            redacted[key] = _redact(value)
        else:
            redacted[key] = value
    return redacted


def audit_event(
    event: str,
    *,
    outcome: str,
    actor_id: UUID | str | None = None,
    organization_id: UUID | str | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Emit one structured audit event; returns the event as logged."""
    record: dict[str, Any] = {
        "event": event,
        "outcome": outcome,
        "actor_id": str(actor_id) if actor_id is not None else None,
        "organization_id": str(organization_id) if organization_id is not None else None,
        "correlation_id": _correlation_id(),
        "metadata": _redact(metadata or {}),
    }
    log_record = {**record, "audit_event": record["event"]}
    del log_record["event"]
    _logger().info("audit.event", **log_record)
    return record


def _correlation_id() -> str | None:
    from omnexa.middleware.correlation import correlation_id_ctx

    return correlation_id_ctx.get()
