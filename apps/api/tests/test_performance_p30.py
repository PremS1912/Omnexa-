"""P30 — Performance core tests.

Measurable plumbing only: percentile math, bounded in-memory metrics,
timing header + authenticated metrics endpoint, TTL cache semantics,
search-result caching, and the benchmark runner. No production
latency claim is made or tested.
"""

import importlib.util
import sys
import uuid
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient

from omnexa.core.cache import TTLCache
from omnexa.domains.search.exceptions import SearchProviderError
from omnexa.domains.search.schemas import SearchResponse, SearchResult
from omnexa.domains.search.service import SearchCacheKey, SearchService
from omnexa.observability.metrics import MetricsRegistry, percentile, summarize_durations


def test_percentile_and_summary_math() -> None:
    values = [float(i) for i in range(1, 101)]  # 1..100 ms
    assert percentile(values, 50) == 50.0
    assert percentile(values, 95) == 95.0
    assert percentile(values, 99) == 99.0
    assert percentile([], 95) == 0.0
    assert percentile([7.0], 95) == 7.0

    summary = summarize_durations(values)
    assert summary["count"] == 100
    assert summary["mean_ms"] == 50.5
    assert summary["p50_ms"] == 50.0
    assert summary["p95_ms"] == 95.0
    assert summary["max_ms"] == 100.0
    assert summarize_durations([])["count"] == 0


def test_registry_counts_errors_and_bounded_samples() -> None:
    registry = MetricsRegistry(max_samples_per_route=3)
    for i in range(5):
        registry.record("GET /healthz", 200, float(i + 1))
    registry.record("GET /healthz", 503, 99.0)
    registry.record("POST /api/v1/search", 200, 12.0)

    snapshot = registry.snapshot()
    assert snapshot["total_requests"] == 7
    routes = {r["route"]: r for r in snapshot["routes"]}
    health = routes["GET /healthz"]
    assert health["count"] == 6  # all-time count
    assert health["error_count"] == 1
    assert health["sample_count"] == 3  # bounded ring
    assert health["max_ms"] == 99.0  # newest samples retained
    assert "per-process" in snapshot["notes"]


def test_ttl_cache_expiry_eviction_and_stats() -> None:
    now = [1000.0]
    cache: TTLCache[str, str] = TTLCache(maxsize=2, ttl_seconds=10.0, clock=lambda: now[0])

    assert cache.get("a") is None
    cache.set("a", "1")
    cache.set("b", "2")
    assert cache.get("a") == "1"  # a now most-recently used
    cache.set("c", "3")  # evicts b (LRU), not a
    assert cache.get("b") is None
    assert cache.get("a") == "1"
    assert cache.get("c") == "3"

    now[0] += 11.0  # past TTL
    assert cache.get("a") is None

    stats = cache.stats()
    assert stats["evictions"] == 1
    assert stats["expirations"] == 1
    assert stats["hits"] == 3
    assert stats["maxsize"] == 2

    cache.set("x", "9")
    assert cache.delete("x") is True
    assert cache.delete("x") is False
    cache.clear()
    assert cache.stats()["size"] == 0


class _CountingProvider:
    name = "counting"
    is_fake = False

    def __init__(self, fail_first: bool = False) -> None:
        self.calls = 0
        self.fail_first = fail_first

    async def search(self, query: str, max_results: int) -> list[SearchResult]:
        self.calls += 1
        if self.fail_first and self.calls == 1:
            raise SearchProviderError()
        return [
            SearchResult(
                title=f"result for {query}",
                url="https://example.com/",
                source="example.com",
                rank=1,
            )
        ]


@pytest.mark.asyncio
async def test_search_results_cached_but_errors_not() -> None:
    provider = _CountingProvider(fail_first=True)
    cache: TTLCache[SearchCacheKey, SearchResponse] = TTLCache(maxsize=8, ttl_seconds=60.0)
    service = SearchService(provider, cache=cache)

    with pytest.raises(SearchProviderError):
        await service.search("Agentforce", 5)
    # Error was not cached: the retry reaches the provider.
    first = await service.search("Agentforce", 5)
    assert first.cached is False
    assert provider.calls == 2

    # Same normalized query + size: cache hit, provider untouched.
    second = await service.search("  agentforce ", 5)
    assert second.cached is True
    assert provider.calls == 2

    # Different size is a different entry.
    third = await service.search("agentforce", 3)
    assert third.cached is False
    assert provider.calls == 3


async def _register(client: AsyncClient, label: str) -> str:
    email = f"{label}-{uuid.uuid4().hex[:8]}@example.com"
    reg = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": "password123"}
    )
    assert reg.status_code in (200, 201), reg.text
    return str(reg.json()["tokens"]["access_token"])


@pytest.mark.asyncio
async def test_timing_header_and_metrics_endpoint(async_client: AsyncClient, monkeypatch) -> None:
    # Global metrics are platform-admin only; run as the operator.
    from omnexa.core.config import Settings

    monkeypatch.setattr(Settings, "is_platform_admin", lambda self, email: True)
    health = await async_client.get("/healthz")
    assert health.status_code == 200
    assert float(health.headers["X-Response-Time-Ms"]) >= 0.0

    anon = await async_client.get("/api/v1/metrics")
    assert anon.status_code in (401, 403)

    token = await _register(async_client, "p30metrics")
    headers = {"Authorization": f"Bearer {token}"}

    # A request with a raw UUID in the path must be recorded under the
    # route template, never the raw id (cardinality + privacy).
    record_id = uuid.uuid4()
    missing = await async_client.get(f"/api/v1/memory/{record_id}", headers=headers)
    assert missing.status_code == 404
    assert "X-Response-Time-Ms" in missing.headers

    response = await async_client.get("/api/v1/metrics", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total_requests"] >= 3
    assert body["uptime_seconds"] >= 0
    assert "per-process" in body["notes"]
    route_keys = [r["route"] for r in body["routes"]]
    assert "GET /healthz" in route_keys
    assert "GET /api/v1/memory/{record_id}" in route_keys
    assert all(str(record_id) not in key for key in route_keys)
    memory_route = next(r for r in body["routes"] if r["route"].endswith("/memory/{record_id}"))
    assert memory_route["count"] >= 1
    assert memory_route["p95_ms"] >= memory_route["p50_ms"] >= 0


@pytest.mark.asyncio
async def test_benchmark_runner_reports_percentiles() -> None:
    script = Path(__file__).resolve().parent.parent / "scripts" / "benchmark.py"
    spec = importlib.util.spec_from_file_location("omnexa_benchmark", script)
    assert spec is not None and spec.loader is not None
    module: Any = importlib.util.module_from_spec(spec)
    sys.modules["omnexa_benchmark"] = module
    spec.loader.exec_module(module)

    report = await module.run_benchmark(
        path="/healthz", requests=20, concurrency=5, warmup=2, token=None
    )
    assert report["requests"] == 20
    assert report["status_counts"] == {"200": 20}
    assert report["count"] == 20
    assert report["p95_ms"] >= report["p50_ms"] >= 0
    assert report["requests_per_second"] > 0
    assert "not production" in report["notes"]
