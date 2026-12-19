"""Competitor Intelligence API routes."""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.competitor.deps import get_competitor_service, get_organization_id
from omnexa.domains.competitor.schemas import (
    CompetitorBenchmarkResponse,
    CompetitorCreateRequest,
    CompetitorKeywordRankingCreateRequest,
    CompetitorKeywordRankingListResponse,
    CompetitorKeywordRankingResponse,
    CompetitorListResponse,
    CompetitorResponse,
    CompetitorUpdateRequest,
    ContentGapAnalysisResponse,
    KeywordGapAnalysisResponse,
)
from omnexa.domains.competitor.service import CompetitorService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/competitors", tags=["Competitor Intelligence"])


@router.post("", response_model=CompetitorResponse, status_code=status.HTTP_201_CREATED)
async def create_competitor(
    payload: CompetitorCreateRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[CompetitorService, Depends(get_competitor_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> CompetitorResponse:
    """Register a new competitor for tracking."""
    try:
        return await service.create_competitor(organization_id, payload)
    except Exception as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to create competitor",
        ) from exc


@router.get("", response_model=CompetitorListResponse)
async def list_competitors(
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[CompetitorService, Depends(get_competitor_service)],
    user: Annotated[User, Depends(get_current_user)],
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=50, ge=1, le=100),
    status_filter: str | None = Query(default=None, alias="status"),
) -> CompetitorListResponse:
    """List tracked competitors for the organization."""
    return await service.list_competitors(
        organization_id, page=page, limit=limit, status=status_filter
    )


@router.get("/keyword-gaps", response_model=KeywordGapAnalysisResponse)
async def get_keyword_gaps(
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[CompetitorService, Depends(get_competitor_service)],
    user: Annotated[User, Depends(get_current_user)],
    competitor_ids: list[UUID] | None = Query(default=None, max_length=50),
    min_search_volume: int = Query(default=0, ge=0),
    max_difficulty: float = Query(default=100.0, ge=0.0, le=100.0),
) -> KeywordGapAnalysisResponse:
    """Analyze keyword gaps between the organization and tracked competitors."""
    return await service.analyze_keyword_gaps(
        organization_id,
        competitor_ids=competitor_ids,
        min_search_volume=min_search_volume,
        max_difficulty=max_difficulty,
    )


@router.get("/benchmark", response_model=CompetitorBenchmarkResponse)
async def get_competitor_benchmark(
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[CompetitorService, Depends(get_competitor_service)],
    user: Annotated[User, Depends(get_current_user)],
    site_id: UUID | None = Query(default=None),
) -> CompetitorBenchmarkResponse:
    """Retrieve comparative benchmarking matrix across organization and competitors."""
    return await service.get_competitor_benchmark(organization_id, site_id=site_id)


@router.get("/{competitor_id}", response_model=CompetitorResponse)
async def get_competitor(
    competitor_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[CompetitorService, Depends(get_competitor_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> CompetitorResponse:
    """Get single competitor profile."""
    competitor = await service.get_competitor(organization_id, competitor_id)
    if not competitor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Competitor not found",
        )
    return competitor


@router.patch("/{competitor_id}", response_model=CompetitorResponse)
async def update_competitor(
    competitor_id: UUID,
    payload: CompetitorUpdateRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[CompetitorService, Depends(get_competitor_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> CompetitorResponse:
    """Update competitor details."""
    updated = await service.update_competitor(organization_id, competitor_id, payload)
    if not updated:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Competitor not found",
        )
    return updated


@router.delete("/{competitor_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_competitor(
    competitor_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[CompetitorService, Depends(get_competitor_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> None:
    """Delete a competitor."""
    deleted = await service.delete_competitor(organization_id, competitor_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Competitor not found",
        )


@router.post(
    "/{competitor_id}/rankings",
    response_model=list[CompetitorKeywordRankingResponse],
    status_code=status.HTTP_201_CREATED,
)
async def record_competitor_rankings(
    competitor_id: UUID,
    payload: CompetitorKeywordRankingCreateRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[CompetitorService, Depends(get_competitor_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> list[CompetitorKeywordRankingResponse]:
    """Ingest keyword rankings for a competitor."""
    try:
        return await service.record_keyword_rankings(organization_id, competitor_id, payload)
    except ValueError as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc
    except Exception as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to record rankings",
        ) from exc


@router.get("/{competitor_id}/rankings", response_model=CompetitorKeywordRankingListResponse)
async def list_competitor_rankings(
    competitor_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[CompetitorService, Depends(get_competitor_service)],
    user: Annotated[User, Depends(get_current_user)],
    keyword: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> CompetitorKeywordRankingListResponse:
    """List keyword rankings for a specific competitor."""
    items, total = await service.list_competitor_rankings(
        organization_id, competitor_id, keyword=keyword, limit=limit, offset=offset
    )
    return CompetitorKeywordRankingListResponse(items=items, total=total)


@router.get("/{competitor_id}/content-gaps", response_model=ContentGapAnalysisResponse)
async def get_content_gaps(
    competitor_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[CompetitorService, Depends(get_competitor_service)],
    user: Annotated[User, Depends(get_current_user)],
    site_id: UUID | None = Query(default=None),
) -> ContentGapAnalysisResponse:
    """Identify content and topical gaps between organization and competitor."""
    try:
        return await service.analyze_content_gaps(
            organization_id, competitor_id, org_site_id=site_id
        )
    except ValueError as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc
