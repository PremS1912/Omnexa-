"""In-process HTTP benchmark for the OMNEXA API (Phase 30).

Measures request latency against the ASGI app directly (httpx
ASGITransport): no network, no TLS, no reverse proxy. The default
target ``/healthz`` does not touch the database; pass ``--path`` (and
``--token`` for authenticated routes) to measure a real endpoint
against whatever ``DATABASE_URL`` points at.

Numbers are this machine, this process, this run — evidence for
comparing before/after a change locally, NOT production p95. Record
the command and output alongside any optimisation claim.

Usage:
    python scripts/benchmark.py --requests 200 --concurrency 10
    python scripts/benchmark.py --path /api/v1/memory --token <jwt>
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any, cast

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))


def _configure_development_defaults() -> None:
    if os.environ.get("APP_ENV", "development") != "development":
        return
    os.environ.setdefault(
        "DATABASE_URL",
        "postgresql+psycopg://omnexa:changeme@127.0.0.1:5432/omnexa",
    )
    os.environ.setdefault("AUTH_ACCESS_TOKEN_SECRET", "dev-only-not-real")


async def run_benchmark(
    *,
    path: str,
    requests: int,
    concurrency: int,
    warmup: int,
    token: str | None,
) -> dict[str, Any]:
    """Run the benchmark and return a JSON-serialisable report."""
    import logging

    import httpx
    import structlog

    # Keep stdout reserved for the JSON report.
    structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.WARNING))

    from omnexa.main import app
    from omnexa.middleware.rate_limit import RateLimitMiddleware
    from omnexa.observability.metrics import summarize_durations

    # The API rate-limits to 100 req/min/path, which would turn a
    # benchmark into a 429 generator. Raise it in this process only
    # (disclosed in the report notes); production is untouched.
    if app.middleware_stack is None:
        app.middleware_stack = app.build_middleware_stack()
    stack: Any = app.middleware_stack
    while stack is not None:
        if isinstance(stack, RateLimitMiddleware):
            stack.max_requests = 10**9
            stack.reset()
            break
        stack = getattr(stack, "app", None)

    headers = {"Authorization": f"Bearer {token}"} if token else {}
    semaphore = asyncio.Semaphore(max(1, concurrency))
    durations_ms: list[float] = []
    statuses: Counter[int] = Counter()

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=cast(Any, app)), base_url="http://benchmark"
    ) as client:

        async def one(record: bool) -> None:
            async with semaphore:
                start = time.perf_counter()
                response = await client.get(path, headers=headers)
                elapsed_ms = (time.perf_counter() - start) * 1000.0
            if record:
                durations_ms.append(elapsed_ms)
                statuses[response.status_code] += 1

        for _ in range(max(0, warmup)):
            await one(record=False)

        wall_start = time.perf_counter()
        await asyncio.gather(*(one(record=True) for _ in range(requests)))
        wall_seconds = time.perf_counter() - wall_start

    summary = summarize_durations(durations_ms)
    return {
        "path": path,
        "requests": requests,
        "concurrency": concurrency,
        "warmup": warmup,
        "status_counts": {str(code): count for code, count in sorted(statuses.items())},
        "wall_seconds": round(wall_seconds, 3),
        "requests_per_second": round(requests / wall_seconds, 1) if wall_seconds else 0.0,
        **summary,
        "notes": (
            "In-process ASGI benchmark: no network/TLS/proxy; rate "
            "limiter raised in-process. Local before/after evidence "
            "only, not production latency."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", default="/healthz")
    parser.add_argument("--requests", type=int, default=200)
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--warmup", type=int, default=10)
    parser.add_argument("--token", default=None, help="Bearer token for authenticated paths")
    args = parser.parse_args()

    _configure_development_defaults()
    report = asyncio.run(
        run_benchmark(
            path=args.path,
            requests=max(1, args.requests),
            concurrency=max(1, args.concurrency),
            warmup=max(0, args.warmup),
            token=args.token,
        )
    )
    sys.stdout.write(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
