"""Health check routes."""

from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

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
    parsed = urlparse(settings.database_url)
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
    conn.close()
