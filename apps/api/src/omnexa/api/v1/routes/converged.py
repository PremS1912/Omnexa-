"""API Router for Converged Intelligence Layer (Phase 36)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.db.session import get_session as get_db
from omnexa.domains.auth.deps import get_current_user, get_member_organization_id
from omnexa.domains.auth.models import User
from omnexa.domains.converged.schemas import (
    ConvergedIntelligenceRunRequest,
    ConvergedIntelligenceRunResponse,
    ConvergedRecommendationDecisionRequest,
    ConvergedRecommendationListResponse,
    ConvergedRecommendationResponse,
    ConvergedRunsListResponse,
)
from omnexa.domains.converged.service import ConvergedIntelligenceService

router = APIRouter(prefix="/intelligence/converged", tags=["converged-intelligence"])


@router.post(
    "/runs",
    response_model=ConvergedIntelligenceRunResponse,
    summary="Trigger Converged Intelligence Analysis Run",
)
async def trigger_converged_run(
    request: ConvergedIntelligenceRunRequest,
    organization_id: Annotated[UUID, Depends(get_member_organization_id)],
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ConvergedIntelligenceRunResponse:
    """Execute the multi-domain autonomous intelligence synthesis loop."""
    service = ConvergedIntelligenceService(db)
    return await service.execute_converged_loop(
        organization_id=organization_id,
        request=request,
        initiated_by_user_id=current_user.id,
    )


@router.get(
    "/runs",
    response_model=ConvergedRunsListResponse,
    summary="List Converged Intelligence Runs",
)
async def list_converged_runs(
    organization_id: Annotated[UUID, Depends(get_member_organization_id)],
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> ConvergedRunsListResponse:
    """List historical converged intelligence runs."""
    service = ConvergedIntelligenceService(db)
    return await service.list_runs(organization_id, limit=limit, offset=offset)


@router.get(
    "/runs/{run_id}",
    response_model=ConvergedIntelligenceRunResponse,
    summary="Get Converged Run Detail",
)
async def get_converged_run(
    run_id: UUID,
    organization_id: Annotated[UUID, Depends(get_member_organization_id)],
    db: AsyncSession = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> ConvergedIntelligenceRunResponse:
    """Get details of a converged intelligence run."""
    service = ConvergedIntelligenceService(db)
    return await service.get_run(organization_id, run_id)


@router.get(
    "/recommendations",
    response_model=ConvergedRecommendationListResponse,
    summary="List Strategic Recommendations",
)
async def list_strategic_recommendations(
    organization_id: Annotated[UUID, Depends(get_member_organization_id)],
    status: str | None = Query(None, description="Filter by status"),
    strategic_pillar: str | None = Query(None, description="Filter by pillar"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> ConvergedRecommendationListResponse:
    """List synthesized strategic recommendations across all domains."""
    service = ConvergedIntelligenceService(db)
    return await service.list_recommendations(
        organization_id=organization_id,
        status=status,
        strategic_pillar=strategic_pillar,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/recommendations/{recommendation_id}",
    response_model=ConvergedRecommendationResponse,
    summary="Get Strategic Recommendation Detail",
)
async def get_strategic_recommendation(
    recommendation_id: UUID,
    organization_id: Annotated[UUID, Depends(get_member_organization_id)],
    db: AsyncSession = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> ConvergedRecommendationResponse:
    """Get details for a strategic recommendation."""
    service = ConvergedIntelligenceService(db)
    return await service.get_recommendation(organization_id, recommendation_id)


@router.post(
    "/recommendations/{recommendation_id}/decide",
    response_model=ConvergedRecommendationResponse,
    summary="Approve or Reject Strategic Recommendation",
)
async def decide_strategic_recommendation(
    recommendation_id: UUID,
    request: ConvergedRecommendationDecisionRequest,
    organization_id: Annotated[UUID, Depends(get_member_organization_id)],
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ConvergedRecommendationResponse:
    """Approve or reject a recommendation and optionally trigger downstream workflow/brief."""
    service = ConvergedIntelligenceService(db)
    return await service.decide_recommendation(
        organization_id=organization_id,
        recommendation_id=recommendation_id,
        request=request,
        decided_by_user_id=current_user.id,
    )
