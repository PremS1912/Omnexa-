"""Lightweight in-process tracing (Phase 28).

Honest scope: span context propagation inside this process plus a
structured log line per finished span. This is not OpenTelemetry and
exports nothing; the span/trace ids ride the existing correlation id
so logs from one request can be joined. If a real tracer is adopted
later, ``start_span`` is the seam to swap.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any


def _logger() -> Any:
    from omnexa.core.logging import get_logger

    return get_logger("observability.tracing")


@dataclass(frozen=True)
class Span:
    name: str
    trace_id: str
    span_id: str
    parent_span_id: str | None


_current_span: ContextVar[Span | None] = ContextVar("current_span", default=None)


def current_span() -> Span | None:
    return _current_span.get()


@contextmanager
def start_span(name: str) -> Iterator[Span]:
    """Run a block as a named span; logs duration + outcome on exit."""
    parent = _current_span.get()
    span = Span(
        name=name,
        trace_id=parent.trace_id if parent else _correlation_id(),
        span_id=uuid.uuid4().hex[:16],
        parent_span_id=parent.span_id if parent else None,
    )
    token = _current_span.set(span)
    started = time.perf_counter()
    status = "ok"
    try:
        yield span
    except BaseException:
        status = "error"
        raise
    finally:
        _current_span.reset(token)
        _logger().info(
            "span.finished",
            span_name=name,
            trace_id=span.trace_id,
            span_id=span.span_id,
            parent_span_id=span.parent_span_id,
            status=status,
            duration_ms=round((time.perf_counter() - started) * 1000, 3),
        )


def _correlation_id() -> str:
    from omnexa.middleware.correlation import get_correlation_id

    return get_correlation_id()
