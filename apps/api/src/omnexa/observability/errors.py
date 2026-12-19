"""Error tracking hooks (Phase 28).

Honest scope: this is in-process error accounting plus a hook point
for a real external tracker (Sentry etc.), not a hosted error service.
Unhandled exceptions are counted by type/code with a bounded ring of
recent occurrences (type, code, route path, correlation id, time —
never exception messages, which can carry user data/secrets), logged
structured, and offered to registered hooks. A hook that raises is
counted and swallowed: error tracking must never break a request.
No hook is registered by default, so nothing is sent anywhere.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


# Logger resolved lazily: core.logging imports middleware.correlation,
# which triggers the middleware package (timing -> observability),
# so a top-level import here would close a cycle.
def _logger() -> Any:
    from omnexa.core.logging import get_logger

    return get_logger("observability.errors")


ErrorHook = Callable[[BaseException, dict[str, Any]], None]

DEFAULT_MAX_RECENT = 100


@dataclass(frozen=True)
class ErrorRecord:
    error_type: str
    code: str
    path: str
    correlation_id: str
    at_monotonic: float


class ErrorTracker:
    """Thread-safe in-process error counts + external-hook dispatch."""

    def __init__(self, max_recent: int = DEFAULT_MAX_RECENT) -> None:
        self._lock = threading.Lock()
        self._counts: dict[str, int] = {}
        self._recent: deque[ErrorRecord] = deque(maxlen=max(1, max_recent))
        self._hooks: list[ErrorHook] = []
        self._hook_failures = 0
        self._total = 0

    def register_hook(self, hook: ErrorHook) -> None:
        """Register an external error-tracker sink (e.g. Sentry)."""
        with self._lock:
            self._hooks.append(hook)

    @property
    def hook_count(self) -> int:
        with self._lock:
            return len(self._hooks)

    def record(
        self,
        exc: BaseException,
        *,
        path: str = "",
        correlation_id: str = "",
    ) -> ErrorRecord:
        code = str(getattr(exc, "code", "") or type(exc).__name__)
        record = ErrorRecord(
            error_type=type(exc).__name__,
            code=code,
            path=path,
            correlation_id=correlation_id,
            at_monotonic=time.monotonic(),
        )
        with self._lock:
            self._total += 1
            self._counts[code] = self._counts.get(code, 0) + 1
            self._recent.append(record)
            hooks = list(self._hooks)
        _logger().error(
            "error.tracked",
            error_type=record.error_type,
            code=code,
            path=path,
            correlation_id=correlation_id,
        )
        context = {
            "code": code,
            "path": path,
            "correlation_id": correlation_id,
        }
        for hook in hooks:
            try:
                hook(exc, context)
            except Exception:
                with self._lock:
                    self._hook_failures += 1
                _logger().warning("error.hook_failed", code=code)
        return record

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "total_errors": self._total,
                "counts_by_code": dict(sorted(self._counts.items())),
                "recent": [
                    {
                        "error_type": r.error_type,
                        "code": r.code,
                        "path": r.path,
                        "correlation_id": r.correlation_id,
                    }
                    for r in self._recent
                ],
                "hooks_registered": len(self._hooks),
                "hook_failures": self._hook_failures,
                "notes": (
                    "In-process error accounting; no external tracker is "
                    "configured unless a hook is registered at startup."
                ),
            }
