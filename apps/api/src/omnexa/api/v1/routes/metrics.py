"""Performance metrics endpoint (Phase 30).

Authenticated: route names, counts and timings are operational data.
Values are in-memory and per-process (see observability/metrics.py).
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from omnexa.domains.auth.deps import require_platform_admin
from omnexa.domains.auth.models import User
from omnexa.observability.errors import ErrorTracker
from omnexa.observability.metrics import MetricsRegistry

router = APIRouter(tags=["Performance"])


class RouteMetrics(BaseModel):
    route: str
    count: int
    error_count: int
    sample_count: int
    mean_ms: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    max_ms: float


class ErrorTrackingSummary(BaseModel):
    total_errors: int
    counts_by_code: dict[str, int]
    hooks_registered: int
    hook_failures: int
    notes: str


class MetricsResponse(BaseModel):
    uptime_seconds: float
    total_requests: int
    status_classes: dict[str, int]
    total_server_errors: int
    max_samples_per_route: int
    routes: list[RouteMetrics]
    error_tracking: ErrorTrackingSummary
    notes: str


@router.get("", response_model=MetricsResponse)
async def get_metrics(
    request: Request,
    # Global (all-tenant) operational stats: platform admins only.
    user: Annotated[User, Depends(require_platform_admin)],
) -> MetricsResponse:
    registry: Any = getattr(request.app.state, "metrics_registry", None)
    if not isinstance(registry, MetricsRegistry):
        registry = MetricsRegistry()
        request.app.state.metrics_registry = registry
    tracker: Any = getattr(request.app.state, "error_tracker", None)
    if not isinstance(tracker, ErrorTracker):
        tracker = ErrorTracker()
        request.app.state.error_tracker = tracker
    snapshot = registry.snapshot()
    snapshot["error_tracking"] = tracker.snapshot()
    return MetricsResponse.model_validate(snapshot)
