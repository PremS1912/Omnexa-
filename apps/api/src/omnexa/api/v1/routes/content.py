"""Content Intelligence API routes (Phase 23)."""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from omnexa.domains.ai_gateway.exceptions import ProviderNotConfigured
from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.content.deps import get_content_service, get_organization_id
from omnexa.domains.content.schemas import (
    ContentApprovalCreate,
    ContentApprovalResponse,
    ContentBriefCreate,
    ContentBriefListResponse,
    ContentBriefResponse,
    ContentBriefUpdate,
    ContentCitationCreate,
    ContentCitationResponse,
    ContentDraftCreate,
    ContentDraftListResponse,
    ContentDraftResponse,
    ContentDraftUpdate,
    ContentOptimizationRequest,
    ContentOptimizationResponse,
    GenerateBriefFromOpportunityRequest,
    GenerateDraftRequest,
    GroundingEvaluationRequest,
    GroundingEvaluationResponse,
)
from omnexa.domains.content.service import ContentService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/content", tags=["Content Intelligence"])


# =============================================================================
# Briefs
# =============================================================================


@router.post("/briefs", response_model=ContentBriefResponse, status_code=status.HTTP_201_CREATED)
async def create_brief(
    payload: ContentBriefCreate,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[ContentService, Depends(get_content_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> ContentBriefResponse:
    """Create a structured content brief."""
    try:
        return await service.create_brief(organization_id, payload)
    except Exception as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to create brief",
        ) from exc


@router.post(
    "/briefs/from-opportunity",
    response_model=ContentBriefResponse,
    status_code=status.HTTP_201_CREATED,
)
async def compile_brief_from_opportunity(
    payload: GenerateBriefFromOpportunityRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[ContentService, Depends(get_content_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> ContentBriefResponse:
    """Compile a grounded content brief from an opportunity."""
    try:
        return await service.compile_brief_from_opportunity(
            organization_id=organization_id,
            opportunity_id=payload.opportunity_id,
            target_audience=payload.target_audience,
            tone=payload.tone,
            target_word_count=payload.target_word_count,
        )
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
            detail="Failed to compile brief from opportunity",
        ) from exc


@router.get("/briefs", response_model=ContentBriefListResponse)
async def list_briefs(
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[ContentService, Depends(get_content_service)],
    user: Annotated[User, Depends(get_current_user)],
    status: Annotated[str | None, Query(description="Filter by status")] = None,
    topic: Annotated[str | None, Query(description="Filter by topic")] = None,
    opportunity_id: Annotated[UUID | None, Query(description="Filter by opportunity")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> ContentBriefListResponse:
    """List content briefs for the organization."""
    return await service.list_briefs(
        organization_id=organization_id,
        status=status,
        topic=topic,
        opportunity_id=opportunity_id,
        page=page,
        limit=limit,
    )


@router.get("/briefs/{brief_id}", response_model=ContentBriefResponse)
async def get_brief(
    brief_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[ContentService, Depends(get_content_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> ContentBriefResponse:
    """Get a content brief by ID."""
    brief = await service.get_brief(organization_id, brief_id)
    if brief is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Content brief not found",
        )
    return brief


@router.patch("/briefs/{brief_id}", response_model=ContentBriefResponse)
async def update_brief(
    brief_id: UUID,
    payload: ContentBriefUpdate,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[ContentService, Depends(get_content_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> ContentBriefResponse:
    """Update a content brief."""
    updated = await service.update_brief(organization_id, brief_id, payload)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Content brief not found",
        )
    return updated


@router.delete("/briefs/{brief_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_brief(
    brief_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[ContentService, Depends(get_content_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> None:
    """Delete a content brief."""
    deleted = await service.delete_brief(organization_id, brief_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Content brief not found",
        )


# =============================================================================
# Drafts
# =============================================================================


@router.post("/drafts", response_model=ContentDraftResponse, status_code=status.HTTP_201_CREATED)
async def create_draft(
    payload: ContentDraftCreate,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[ContentService, Depends(get_content_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> ContentDraftResponse:
    """Create a content draft manually."""
    try:
        return await service.create_draft(organization_id, payload)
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
            detail="Failed to create draft",
        ) from exc


@router.post(
    "/drafts/generate", response_model=ContentDraftResponse, status_code=status.HTTP_201_CREATED
)
async def generate_grounded_draft(
    payload: GenerateDraftRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[ContentService, Depends(get_content_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> ContentDraftResponse:
    """Generate a grounded content draft via AI Gateway adhering to the brief."""
    try:
        return await service.generate_grounded_draft(organization_id, payload)
    except ProviderNotConfigured as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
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
            detail="Failed to generate draft",
        ) from exc


@router.get("/drafts", response_model=ContentDraftListResponse)
async def list_drafts(
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[ContentService, Depends(get_content_service)],
    user: Annotated[User, Depends(get_current_user)],
    brief_id: Annotated[UUID | None, Query(description="Filter by brief ID")] = None,
    status: Annotated[str | None, Query(description="Filter by status")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> ContentDraftListResponse:
    """List content drafts for the organization."""
    return await service.list_drafts(
        organization_id=organization_id,
        brief_id=brief_id,
        status=status,
        page=page,
        limit=limit,
    )


@router.get("/drafts/{draft_id}", response_model=ContentDraftResponse)
async def get_draft(
    draft_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[ContentService, Depends(get_content_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> ContentDraftResponse:
    """Get a content draft by ID."""
    draft = await service.get_draft(organization_id, draft_id)
    if draft is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Content draft not found",
        )
    return draft


@router.patch("/drafts/{draft_id}", response_model=ContentDraftResponse)
async def update_draft(
    draft_id: UUID,
    payload: ContentDraftUpdate,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[ContentService, Depends(get_content_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> ContentDraftResponse:
    """Update a content draft."""
    updated = await service.update_draft(organization_id, draft_id, payload)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Content draft not found",
        )
    return updated


@router.delete("/drafts/{draft_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_draft(
    draft_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[ContentService, Depends(get_content_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> None:
    """Delete a content draft."""
    deleted = await service.delete_draft(organization_id, draft_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Content draft not found",
        )


# =============================================================================
# Approvals
# =============================================================================


@router.post("/drafts/{draft_id}/approve", response_model=ContentApprovalResponse)
async def decide_draft(
    draft_id: UUID,
    payload: ContentApprovalCreate,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[ContentService, Depends(get_content_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> ContentApprovalResponse:
    """Record an approval, rejection, or revision decision on a draft."""
    try:
        return await service.decide_draft(
            organization_id=organization_id,
            draft_id=draft_id,
            user_id=user.id,
            payload=payload,
        )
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
            detail="Failed to record approval decision",
        ) from exc


# =============================================================================
# Citations
# =============================================================================


@router.post(
    "/drafts/{draft_id}/citations",
    response_model=ContentCitationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_citation(
    draft_id: UUID,
    payload: ContentCitationCreate,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[ContentService, Depends(get_content_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> ContentCitationResponse:
    """Add a structural citation to a draft."""
    try:
        return await service.add_citation(organization_id, draft_id, payload)
    except ValueError as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc


@router.get("/drafts/{draft_id}/citations", response_model=list[ContentCitationResponse])
async def list_citations(
    draft_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[ContentService, Depends(get_content_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> list[ContentCitationResponse]:
    """List all structural citations for a draft."""
    return await service.list_citations(organization_id, draft_id)


# =============================================================================
# Grounding & Optimization
# =============================================================================


@router.post("/grounding/evaluate", response_model=GroundingEvaluationResponse)
async def evaluate_grounding(
    payload: GroundingEvaluationRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[ContentService, Depends(get_content_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> GroundingEvaluationResponse:
    """Evaluate grounding of a draft or raw text against evidence."""
    try:
        return await service.evaluate_grounding(organization_id, payload)
    except ValueError as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc


@router.post("/optimization/evaluate", response_model=ContentOptimizationResponse)
async def evaluate_optimization(
    payload: ContentOptimizationRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[ContentService, Depends(get_content_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> ContentOptimizationResponse:
    """Evaluate content optimization score and SEO recommendations."""
    try:
        return await service.optimize_draft(organization_id, payload)
    except ValueError as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc
