# Performance (Phase 30)

**Status:** measurable core implemented 19 December 2026. Roadmap rule:
performance work is driven strictly by measured bottlenecks, and every
optimisation needs before/after evidence. This phase builds the
measurement plumbing; it does not claim the system is fast.

## What exists

- **Timing middleware** (outermost): measures every request, sets
  `X-Response-Time-Ms`, and records count / 5xx errors / duration
  samples per route template (`GET /api/v1/memory/{record_id}` — raw
  ids never appear in metric keys).
- **`GET /api/v1/metrics`** (authenticated): per-route count,
  error_count, sample_count, mean/p50/p95/p99/max ms, process uptime.
- **TTL cache helper** (`omnexa.core.cache.TTLCache`): bounded LRU,
  per-entry TTL, hit/miss/eviction/expiration stats. Currently used
  for public web-search results (60s, 256 entries, `cached=true` in
  the response; provider errors are never cached). No tenant/user
  data is cached in a shared instance.
- **Benchmark script** (`apps/api/scripts/benchmark.py`): in-process
  ASGI requests with warmup/concurrency, JSON report with
  mean/p50/p95/p99/max and status counts.

```bash
cd apps/api
python scripts/benchmark.py --requests 200 --concurrency 10
python scripts/benchmark.py --path /api/v1/memory --token <jwt>
```

## Honest limits

- Metrics are **in-memory and per-process**: reset on restart, not
  aggregated across workers/replicas, percentiles are nearest-rank
  over a bounded ring of the last 1000 samples per route (counts are
  all-time for the process). This is bottleneck-finding plumbing, not
  Prometheus/monitoring/alerting.
- The benchmark is **in-process**: no network, TLS or proxy; the rate
  limiter is raised inside the benchmark process only (disclosed in
  its output). `/healthz` does not touch the database. Numbers are
  local before/after evidence, never production p95.
- No load test against a deployed environment, no database query
  profiling, and no optimisation has been justified by these numbers
  yet — that is the next step, driven by what the metrics show.

## First recorded measurements (19 Dec 2026, shared dev VM, 1.5 CPU)

`GET /healthz`, in-process, warmup 10–20:

| Run | Requests | Concurrency | p50 | p95 | p99 | req/s |
|---|---|---|---|---|---|---|
| Sequential | 100 | 1 | 1.65 ms | 4.08 ms | 57.77 ms | 246 |
| Concurrent | 200 | 10 | 16.06 ms | 65.83 ms | 188.78 ms | 291 |

The concurrent numbers mostly show CPU contention on the shared VM
(and several `BaseHTTPMiddleware` layers), not endpoint cost. Treat
as a baseline to compare against on the same machine, nothing more.
