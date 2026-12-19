"""Health check routes (Phase 28 readiness depth).

``/healthz`` is liveness only: the process is up. It never touches
dependencies, so a database outage does not make orchestrators kill
an otherwise healthy process.

``/readyz`` is readiness: it really queries the database (``SELECT 1``
plus the Alembic revision when present) and reports configuration
state that affects serving (production trusted hosts, AI provider).
Only a failed database makes it ``not_ready`` (HTTP 503); optional
capabilities (AI provider) report ``degraded`` while the API itself
stays ready, because most routes do not need a model. Details never
include credentials or connection strings.
"""

import asyncio
import time
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import psycopg
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from omnexa.core.config import Settings, settings

router = APIRouter()

_STARTED_MONOTONIC = time.monotonic()


@router.get("/healthz", tags=["Health"])
async def healthz() -> dict[str, Any]:
    """Liveness check - process is running."""
    return {
        "status": "healthy",
        "timestamp": datetime.now(UTC).isoformat(),
        "version": "0.1.0",
        "uptime_seconds": round(time.monotonic() - _STARTED_MONOTONIC, 3),
    }


@router.get("/readyz", tags=["Health"])
async def readyz(request: Request) -> JSONResponse:
    """Readiness check - database queryable, config sane for serving."""
    cfg: Settings = getattr(request.app.state, "settings", None) or settings
    checks: list[dict[str, Any]] = []

    started = time.perf_counter()
    try:
        revision = await asyncio.to_thread(_check_database, cfg)
        detail = "SELECT 1 ok"
        if revision:
            detail += f"; migration revision {revision}"
        checks.append(
            {
                "name": "database",
                "status": "pass",
                "detail": detail,
                "latency_ms": round((time.perf_counter() - started) * 1000, 2),
            }
        )
    except Exception:
        checks.append(
            {
                "name": "database",
                "status": "fail",
                "detail": "Connection or query failed",
                "latency_ms": round((time.perf_counter() - started) * 1000, 2),
            }
        )

    if cfg.is_production and not cfg.trusted_hosts:
        checks.append(
            {
                "name": "trusted_hosts",
                "status": "degraded",
                "detail": "TRUSTED_HOSTS unset: only health endpoints reachable",
            }
        )
    else:
        checks.append(
            {"name": "trusted_hosts", "status": "pass", "detail": "Configured or not required"}
        )

    provider = cfg.ai_provider.strip().lower()
    if provider == "omniroute":
        # OmniRoute is the designated AI route (ADR-0024): report
        # configured vs actually reachable honestly. Only the host is
        # shown — never the gateway key.
        from omnexa.domains.ai_gateway.adapters import OmniRouteAdapter

        base_url = (
            cfg.ai_base_url.strip()
            or getattr(cfg, "omniroute_base_url", "http://localhost:20128/api/v1").strip()
        )
        host = urlparse(base_url).hostname or "unknown"
        adapter = OmniRouteAdapter(
            base_url=base_url,
            api_key=cfg.ai_api_key.strip() or getattr(cfg, "omniroute_api_key", "").strip(),
        )
        if await adapter.ping():
            checks.append(
                {
                    "name": "ai_provider",
                    "status": "pass",
                    "detail": f"OmniRoute configured and reachable at {host}",
                }
            )
        else:
            checks.append(
                {
                    "name": "ai_provider",
                    "status": "degraded",
                    "detail": (
                        f"OmniRoute configured at {host} but not reachable; "
                        "AI routes fail closed with 503 until it is up"
                    ),
                }
            )
    elif provider and provider != "test" and cfg.ai_model.strip():
        checks.append(
            {"name": "ai_provider", "status": "pass", "detail": f"Provider {provider} configured"}
        )
    elif cfg.is_production:
        checks.append(
            {
                "name": "ai_provider",
                "status": "degraded",
                "detail": "No real AI provider configured; AI routes fail closed with 503",
            }
        )
    else:
        checks.append(
            {
                "name": "ai_provider",
                "status": "degraded",
                "detail": "No real AI provider configured; development test adapter in use",
            }
        )

    if any(c["status"] == "fail" for c in checks):
        status, http_status = "not_ready", 503
    elif any(c["status"] == "degraded" for c in checks):
        status, http_status = "degraded", 200
    else:
        status, http_status = "ready", 200

    return JSONResponse(
        status_code=http_status,
        content={
            "status": status,
            "timestamp": datetime.now(UTC).isoformat(),
            "environment": cfg.app_env,
            "checks": checks,
        },
    )


def _check_database(cfg: Settings) -> str | None:
    """SELECT 1 + Alembic revision via sync psycopg (run in a thread)."""
    parsed = urlparse(cfg.database_url)
    # Unix-socket URLs carry the socket directory in ?host=, not the netloc.
    socket_host = parse_qs(parsed.query).get("host", [None])[0]
    host = parsed.hostname or socket_host
    if parsed.scheme not in {"postgresql", "postgresql+psycopg"} or not host:
        raise ValueError("Cannot parse DATABASE_URL")

    conn = psycopg.connect(
        host=host,
        port=parsed.port or 5432,
        user=unquote(parsed.username) if parsed.username else None,
        password=unquote(parsed.password) if parsed.password else None,
        dbname=parsed.path.lstrip("/") or None,
        connect_timeout=3,
    )
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
            if not _has_alembic_table(cursor):
                return None
            cursor.execute("SELECT version_num FROM alembic_version LIMIT 1")
            row = cursor.fetchone()
            return str(row[0]) if row else None
    finally:
        conn.close()


def _has_alembic_table(cursor: Any) -> bool:
    cursor.execute("SELECT to_regclass('public.alembic_version')")
    row = cursor.fetchone()
    return bool(row and row[0])
