"""Request timing middleware (Phase 30).

Measures wall-clock duration per request, records it in the in-memory
:class:`~omnexa.observability.metrics.MetricsRegistry` under the route
template (never raw ids, to bound cardinality), and exposes it as the
``X-Response-Time-Ms`` response header.
"""

from __future__ import annotations

import re
import time
from typing import Any

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from omnexa.observability.metrics import MetricsRegistry
from omnexa.observability.tracing import start_span

_ID_SEGMENT = re.compile(r"^(?:[0-9a-fA-F]{8}-[0-9a-fA-F-]{27,}|[0-9]+|[0-9a-fA-F]{24,})$")


def route_key(request: Request) -> str:
    """``METHOD /route/template`` with id-like segments collapsed.

    Included routers report a relative template (e.g. ``/{record_id}``)
    without their mount prefix, so the template is aligned onto the
    tail of the actual path: parameter positions keep their names,
    literal segments must match, and anything else falls back to
    collapsing id-like path segments. Raw ids never appear in keys.
    """
    path_segments = [seg for seg in request.url.path.split("/") if seg != ""]
    route = request.scope.get("route")
    template = getattr(route, "path", None)
    if isinstance(template, str) and template:
        template_segments = [seg for seg in template.split("/") if seg != ""]
        if len(template_segments) <= len(path_segments):
            offset = len(path_segments) - len(template_segments)
            aligned: list[str] = []
            matches = True
            for i, segment in enumerate(template_segments):
                actual = path_segments[offset + i]
                if segment.startswith("{") and segment.endswith("}"):
                    aligned.append(segment)
                elif segment == actual:
                    aligned.append(segment)
                else:
                    matches = False
                    break
            if matches:
                return f"{request.method} /" + "/".join(path_segments[:offset] + aligned)
    segments = ["{id}" if _ID_SEGMENT.match(segment) else segment for segment in path_segments]
    return f"{request.method} /" + "/".join(segments)


class TimingMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: Any, registry: MetricsRegistry) -> None:
        super().__init__(app)
        self.registry = registry

    async def dispatch(self, request: Request, call_next: Any) -> Any:
        start = time.perf_counter()
        with start_span("http.request") as span:
            try:
                response = await call_next(request)
            except Exception:
                duration_ms = (time.perf_counter() - start) * 1000.0
                self.registry.record(route_key(request), 500, duration_ms)
                raise
            duration_ms = (time.perf_counter() - start) * 1000.0
            self.registry.record(route_key(request), response.status_code, duration_ms)
            response.headers["X-Response-Time-Ms"] = f"{duration_ms:.2f}"
            response.headers["X-Trace-Id"] = span.trace_id
            return response
