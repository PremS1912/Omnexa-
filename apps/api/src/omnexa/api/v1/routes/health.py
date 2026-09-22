"""Health check routes."""

import re
from datetime import UTC, datetime
from typing import Any

import psycopg
from fastapi import APIRouter

from omnexa.core.config import settings

router = APIRouter()


@router.get("/healthz", tags=["Health"])
async def healthz() -> dict[str, Any]:
    """Liveness check - process is running."""
    return {
        "status": "healthy",
        "timestamp": datetime.now(UTC).isoformat(),
        "version": "0.1.0",
    }


@router.get("/readyz", tags=["Health"])
async def readyz() -> dict[str, Any]:
    """Readiness check - database and dependencies available."""
    checks: list[dict[str, Any]] = []
    try:
        _check_database_connection()
        checks.append({"name": "database", "status": "pass", "detail": "Connected"})
    except Exception:
        checks.append({"name": "database", "status": "fail", "detail": "Connection failed"})

    status = "ready" if all(c["status"] == "pass" for c in checks) else "not_ready"

    return {
        "status": status,
        "timestamp": datetime.now(UTC).isoformat(),
        "checks": checks,
    }


def _check_database_connection() -> None:
    """Check database connectivity using sync psycopg (avoids event loop issues on Windows)."""
    url = settings.database_url
    match = re.match(
        r"postgresql(?:\+psycopg)?://([^:]+):([^@]+)@([^:]+):(\d+)/(.+)",
        url,
    )
    if not match:
        raise ValueError(f"Cannot parse DATABASE_URL: {url}")

    user, password, host, port, dbname = match.groups()
    conn = psycopg.connect(
        host=host,
        port=int(port),
        user=user,
        password=password,
        dbname=dbname,
        connect_timeout=3,
    )
    conn.close()
