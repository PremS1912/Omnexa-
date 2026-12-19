"""In-memory request metrics (Phase 30).

Honest scope: per-process only. Counts and duration samples live in
this process's memory, reset on restart, and are NOT aggregated across
workers/replicas. Duration percentiles are computed from a bounded
ring of recent samples per route (nearest-rank), while request/error
counts are all-time for the process. This is measurement plumbing for
finding bottlenecks, not a monitoring system.
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

DEFAULT_MAX_SAMPLES_PER_ROUTE = 1000


def percentile(sorted_values: list[float], pct: float) -> float:
    """Nearest-rank percentile of an ascending-sorted list."""
    if not sorted_values:
        return 0.0
    rank = math.ceil(pct / 100.0 * len(sorted_values))
    index = max(0, min(rank - 1, len(sorted_values) - 1))
    return sorted_values[index]


def summarize_durations(durations_ms: list[float]) -> dict[str, float | int]:
    """Count/mean/p50/p95/p99/max for a list of durations (ms)."""
    if not durations_ms:
        return {
            "count": 0,
            "mean_ms": 0.0,
            "p50_ms": 0.0,
            "p95_ms": 0.0,
            "p99_ms": 0.0,
            "max_ms": 0.0,
        }
    ordered = sorted(durations_ms)
    return {
        "count": len(ordered),
        "mean_ms": round(sum(ordered) / len(ordered), 3),
        "p50_ms": round(percentile(ordered, 50), 3),
        "p95_ms": round(percentile(ordered, 95), 3),
        "p99_ms": round(percentile(ordered, 99), 3),
        "max_ms": round(ordered[-1], 3),
    }


@dataclass
class _RouteStats:
    count: int = 0
    error_count: int = 0
    samples_ms: deque[float] = field(default_factory=deque)


class MetricsRegistry:
    """Thread-safe per-route request counts and duration samples."""

    def __init__(self, max_samples_per_route: int = DEFAULT_MAX_SAMPLES_PER_ROUTE) -> None:
        self._max_samples = max(1, max_samples_per_route)
        self._routes: dict[str, _RouteStats] = {}
        self._lock = threading.Lock()
        self._started_monotonic = time.monotonic()
        self._total_requests = 0
        self._status_classes: dict[str, int] = {"2xx": 0, "3xx": 0, "4xx": 0, "5xx": 0, "other": 0}

    def record(self, route_key: str, status_code: int, duration_ms: float) -> None:
        with self._lock:
            stats = self._routes.get(route_key)
            if stats is None:
                stats = _RouteStats(samples_ms=deque(maxlen=self._max_samples))
                self._routes[route_key] = stats
            stats.count += 1
            if status_code >= 500:
                stats.error_count += 1
            stats.samples_ms.append(duration_ms)
            self._total_requests += 1
            status_class = f"{status_code // 100}xx"
            if status_class not in self._status_classes:
                status_class = "other"
            self._status_classes[status_class] += 1

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            routes: list[dict[str, Any]] = []
            for route_key in sorted(self._routes):
                stats = self._routes[route_key]
                summary = summarize_durations(list(stats.samples_ms))
                routes.append(
                    {
                        "route": route_key,
                        "count": stats.count,
                        "error_count": stats.error_count,
                        "sample_count": summary["count"],
                        "mean_ms": summary["mean_ms"],
                        "p50_ms": summary["p50_ms"],
                        "p95_ms": summary["p95_ms"],
                        "p99_ms": summary["p99_ms"],
                        "max_ms": summary["max_ms"],
                    }
                )
            return {
                "uptime_seconds": round(time.monotonic() - self._started_monotonic, 3),
                "total_requests": self._total_requests,
                "status_classes": dict(self._status_classes),
                "total_server_errors": self._status_classes["5xx"],
                "max_samples_per_route": self._max_samples,
                "routes": routes,
                "notes": (
                    "In-memory, per-process metrics: reset on restart, not "
                    "aggregated across workers. Percentiles are nearest-rank "
                    "over the bounded recent-sample ring per route; counts "
                    "are all-time for this process."
                ),
            }
