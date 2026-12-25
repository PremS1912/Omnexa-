"""Self-healing status / incidents / diagnosis API."""

from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import Settings, settings
from omnexa.db.session import get_session
from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.self_healing.models import SelfHealingIncident
from omnexa.domains.self_healing.service import diagnose, get_watchdog

router = APIRouter()


def _cfg(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or settings


@router.get("/status")
async def self_healing_status(
    request: Request,
    session: AsyncSession = Depends(get_session),
    _user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Current provider state; auto-checks on app open if never checked."""
    cfg = _cfg(request)
    watchdog = get_watchdog(cfg)
    if watchdog.last_probe is None:
        return await diagnose(cfg, watchdog, session=session, trigger="app_open")
    status = watchdog.status()
    row = await session.scalar(
        select(SelfHealingIncident).order_by(SelfHealingIncident.created_at.desc()).limit(1)
    )
    status["last_incident"] = row.to_dict() if row else None
    return status


@router.post("/diagnose")
async def self_healing_diagnose(
    request: Request,
    session: AsyncSession = Depends(get_session),
    _user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Run the diagnosis sub-agent now (login / error / manual)."""
    cfg = _cfg(request)
    return await diagnose(cfg, get_watchdog(cfg), session=session, trigger="manual")


@router.get("/incidents")
async def self_healing_incidents(
    session: AsyncSession = Depends(get_session),
    _user: User = Depends(get_current_user),
    limit: int = 20,
) -> dict[str, Any]:
    rows = (
        await session.scalars(
            select(SelfHealingIncident)
            .order_by(SelfHealingIncident.created_at.desc())
            .limit(min(limit, 100))
        )
    ).all()
    return {"incidents": [row.to_dict() for row in rows]}
