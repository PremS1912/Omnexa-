"""Daily Opportunity Engine API routes (Phase 22)."""

import logging
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.opportunities.deps import get_opportunity_service, get_organization_id
from omnexa.domains.opportunities.schemas import (
    DailyBriefResponse,
    OpportunityCreate,
    OpportunityDecayRequest,
    OpportunityDecayResponse,
    OpportunityDecisionCreate,
    OpportunityDecisionResponse,
    OpportunityGenerateRequest,
    OpportunityGenerateResponse,
    OpportunityListResponse,
    OpportunityOutcomeCreate,
    OpportunityOutcomeResponse,
    OpportunityResponse,
    OpportunityUpdate,
)
from omnexa.domains.opportunities.service import OpportunityService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/opportunities", tags=["Daily Opportunity Engine"])


# =============================================================================
# Daily Brief
# =============================================================================


@router.get("/daily-brief", response_model=DailyBriefResponse)
async def get_daily_brief(
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[OpportunityService, Depends(get_opportunity_service)],
    user: Annotated[User, Depends(get_current_user)],
    brief_date: Annotated[str | None, Query(description="YYYY-MM-DD date")] = None,
    limit: Annotated[int, Query(ge=1, le=20, description="Max items in brief")] = 5,
    force_refresh: Annotated[bool, Query(description="Force re-ranking")] = False,
) -> DailyBriefResponse:
    """Get or compile the deterministic Daily Brief."""
    try:
        return await service.get_or_compile_daily_brief(
            organization_id=organization_id,
            brief_date=brief_date,
            limit=limit,
            force_refresh=force_refresh,
        )
    except Exception as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to compile daily brief",
        ) from exc


@router.get("/briefs/history")
async def list_daily_briefs(
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[OpportunityService, Depends(get_opportunity_service)],
    user: Annotated[User, Depends(get_current_user)],
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict[str, Any]:
    """List historical daily briefs."""
    try:
        items, total = await service.list_daily_briefs(
            organization_id=organization_id, page=page, limit=limit
        )
        return {
            "items": items,
            "total": total,
            "page": page,
            "limit": limit,
        }
    except Exception as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to list daily briefs",
        ) from exc


# =============================================================================
# Batch Generation & Decay
# =============================================================================


@router.post("/generate", response_model=OpportunityGenerateResponse)
async def generate_opportunities(
    payload: OpportunityGenerateRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[OpportunityService, Depends(get_opportunity_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> OpportunityGenerateResponse:
    """Harvest findings across domains, score deterministically, and persist candidates."""
    try:
        return await service.generate_opportunities(organization_id, payload)
    except Exception as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to generate opportunities",
        ) from exc


@router.post("/decay", response_model=OpportunityDecayResponse)
async def decay_opportunities(
    payload: OpportunityDecayRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[OpportunityService, Depends(get_opportunity_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> OpportunityDecayResponse:
    """Evaluate staleness, apply decay factor, and retire expired candidates."""
    try:
        return await service.decay_and_expire(
            organization_id=organization_id,
            decay_factor=payload.decay_factor,
            staleness_threshold_days=payload.staleness_threshold_days,
        )
    except Exception as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to decay opportunities",
        ) from exc


# =============================================================================
# Opportunities CRUD
# =============================================================================


@router.get("", response_model=OpportunityListResponse)
async def list_opportunities(
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[OpportunityService, Depends(get_opportunity_service)],
    user: Annotated[User, Depends(get_current_user)],
    status: Annotated[str | None, Query(description="Filter by status")] = None,
    kind: Annotated[str | None, Query(description="Filter by kind")] = None,
    min_score: Annotated[float | None, Query(description="Min composite score")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> OpportunityListResponse:
    """List opportunities for an organization."""
    return await service.list_opportunities(
        organization_id=organization_id,
        status=status,
        kind=kind,
        min_score=min_score,
        page=page,
        limit=limit,
    )


@router.post("", response_model=OpportunityResponse, status_code=status.HTTP_201_CREATED)
async def create_opportunity(
    payload: OpportunityCreate,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[OpportunityService, Depends(get_opportunity_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> OpportunityResponse:
    """Propose or manually create a candidate opportunity."""
    try:
        return await service.create_opportunity(organization_id, payload)
    except Exception as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to create opportunity",
        ) from exc


@router.get("/{opportunity_id}", response_model=OpportunityResponse)
async def get_opportunity(
    opportunity_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[OpportunityService, Depends(get_opportunity_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> OpportunityResponse:
    """Get opportunity details with linked evidences, decisions, and outcomes."""
    opp = await service.get_opportunity(organization_id, opportunity_id)
    if not opp:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Opportunity {opportunity_id} not found",
        )
    return opp


@router.patch("/{opportunity_id}", response_model=OpportunityResponse)
async def update_opportunity(
    opportunity_id: UUID,
    payload: OpportunityUpdate,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[OpportunityService, Depends(get_opportunity_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> OpportunityResponse:
    """Update opportunity attributes."""
    try:
        return await service.update_opportunity(organization_id, opportunity_id, payload)
    except Exception as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to update opportunity",
        ) from exc


@router.delete("/{opportunity_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_opportunity(
    opportunity_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[OpportunityService, Depends(get_opportunity_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> None:
    """Delete an opportunity."""
    deleted = await service.delete_opportunity(organization_id, opportunity_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Opportunity {opportunity_id} not found",
        )


# =============================================================================
# Decisions & Outcomes
# =============================================================================


@router.post("/{opportunity_id}/decisions", response_model=OpportunityDecisionResponse)
async def record_decision(
    opportunity_id: UUID,
    payload: OpportunityDecisionCreate,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[OpportunityService, Depends(get_opportunity_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> OpportunityDecisionResponse:
    """Record an approve, dismiss, or defer decision."""
    try:
        return await service.record_decision(
            organization_id=organization_id,
            opportunity_id=opportunity_id,
            request=payload,
            actor_user_id=user.id,
        )
    except Exception as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to record decision",
        ) from exc


@router.post("/{opportunity_id}/outcomes", response_model=OpportunityOutcomeResponse)
async def record_outcome(
    opportunity_id: UUID,
    payload: OpportunityOutcomeCreate,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[OpportunityService, Depends(get_opportunity_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> OpportunityOutcomeResponse:
    """Record post-execution measured results and impact delta."""
    try:
        return await service.record_outcome(
            organization_id=organization_id,
            opportunity_id=opportunity_id,
            request=payload,
        )
    except Exception as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to record outcome",
        ) from exc
