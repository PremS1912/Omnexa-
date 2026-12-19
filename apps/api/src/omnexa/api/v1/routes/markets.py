"""Market Intelligence API routes."""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status

from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.competitor.deps import get_competitor_service, get_organization_id
from omnexa.domains.competitor.schemas import (
    DetectSignalsRequest,
    MarketCreateRequest,
    MarketListResponse,
    MarketResponse,
    MarketShareOfVoiceResponse,
    MarketSignalListResponse,
    MarketSignalResponse,
    MarketUpdateRequest,
)
from omnexa.domains.competitor.service import CompetitorService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/markets", tags=["Market Intelligence"])


@router.post("", response_model=MarketResponse, status_code=status.HTTP_201_CREATED)
async def create_market(
    payload: MarketCreateRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[CompetitorService, Depends(get_competitor_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> MarketResponse:
    """Create a new target market definition."""
    try:
        return await service.create_market(organization_id, payload)
    except Exception as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to create market",
        ) from exc


@router.get("", response_model=MarketListResponse)
async def list_markets(
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[CompetitorService, Depends(get_competitor_service)],
    user: Annotated[User, Depends(get_current_user)],
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=50, ge=1, le=100),
) -> MarketListResponse:
    """List defined target markets for the organization."""
    return await service.list_markets(organization_id, page=page, limit=limit)


@router.get("/signals", response_model=MarketSignalListResponse)
async def list_all_market_signals(
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[CompetitorService, Depends(get_competitor_service)],
    user: Annotated[User, Depends(get_current_user)],
    signal_type: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> MarketSignalListResponse:
    """List market signals across all markets."""
    return await service.list_market_signals(
        organization_id=organization_id,
        signal_type=signal_type,
        severity=severity,
        limit=limit,
        offset=offset,
    )


@router.post("/detect-signals", response_model=list[MarketSignalResponse])
async def detect_market_signals(
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[CompetitorService, Depends(get_competitor_service)],
    user: Annotated[User, Depends(get_current_user)],
    payload: DetectSignalsRequest | None = Body(default=None),
) -> list[MarketSignalResponse]:
    """Trigger automated market signal and movement detection."""
    return await service.detect_market_signals(organization_id, payload=payload)


@router.get("/{market_id}", response_model=MarketResponse)
async def get_market(
    market_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[CompetitorService, Depends(get_competitor_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> MarketResponse:
    """Get single market definition."""
    market = await service.get_market(organization_id, market_id)
    if not market:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Market not found",
        )
    return market


@router.patch("/{market_id}", response_model=MarketResponse)
async def update_market(
    market_id: UUID,
    payload: MarketUpdateRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[CompetitorService, Depends(get_competitor_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> MarketResponse:
    """Update a market definition."""
    updated = await service.update_market(organization_id, market_id, payload)
    if not updated:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Market not found",
        )
    return updated


@router.delete("/{market_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_market(
    market_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[CompetitorService, Depends(get_competitor_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> None:
    """Delete a market definition."""
    deleted = await service.delete_market(organization_id, market_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Market not found",
        )


@router.get("/{market_id}/share-of-voice", response_model=MarketShareOfVoiceResponse)
async def get_market_share_of_voice(
    market_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[CompetitorService, Depends(get_competitor_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> MarketShareOfVoiceResponse:
    """Calculate and retrieve Share of Voice across tracked competitors in this market."""
    try:
        return await service.calculate_market_share_of_voice(organization_id, market_id)
    except ValueError as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc


@router.get("/{market_id}/signals", response_model=MarketSignalListResponse)
async def list_market_signals_for_market(
    market_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[CompetitorService, Depends(get_competitor_service)],
    user: Annotated[User, Depends(get_current_user)],
    signal_type: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> MarketSignalListResponse:
    """List signals detected for a specific market."""
    return await service.list_market_signals(
        organization_id=organization_id,
        market_id=market_id,
        signal_type=signal_type,
        severity=severity,
        limit=limit,
        offset=offset,
    )
