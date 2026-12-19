"""Model Routing API routes (Phase 25)."""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.routing.deps import get_organization_id, get_routing_service
from omnexa.domains.routing.exceptions import (
    NoEligibleModelError,
    PrivacyViolationError,
    RoutingNotConfigured,
    RoutingPolicyAlreadyExists,
    RoutingPolicyNotFound,
    RoutingRuleNotFound,
)
from omnexa.domains.routing.schemas import (
    ModelRoutingPolicyCreate,
    ModelRoutingPolicyListResponse,
    ModelRoutingPolicyRead,
    ModelRoutingPolicyUpdate,
    RoutingAuditRecordListResponse,
    RoutingDecisionRequest,
    RoutingDecisionResponse,
    RoutingRuleCreate,
    RoutingRuleRead,
    RoutingRuleUpdate,
)
from omnexa.domains.routing.service import RoutingService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/routing", tags=["Model Routing"])


# =============================================================================
# Policies
# =============================================================================


@router.post(
    "/policies",
    response_model=ModelRoutingPolicyRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_policy(
    payload: ModelRoutingPolicyCreate,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[RoutingService, Depends(get_routing_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> ModelRoutingPolicyRead:
    """Create a new model routing policy."""
    try:
        return await service.create_policy(organization_id, payload)
    except RoutingPolicyAlreadyExists as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc


@router.get("/policies", response_model=ModelRoutingPolicyListResponse)
async def list_policies(
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[RoutingService, Depends(get_routing_service)],
    user: Annotated[User, Depends(get_current_user)],
    is_active: Annotated[bool | None, Query(description="Filter by active status")] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> ModelRoutingPolicyListResponse:
    """List model routing policies for the organization."""
    return await service.list_policies(
        organization_id, is_active=is_active, offset=offset, limit=limit
    )


@router.get("/policies/{policy_id}", response_model=ModelRoutingPolicyRead)
async def get_policy(
    policy_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[RoutingService, Depends(get_routing_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> ModelRoutingPolicyRead:
    """Retrieve a routing policy by ID."""
    try:
        return await service.get_policy(organization_id, policy_id)
    except RoutingPolicyNotFound as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc


@router.put("/policies/{policy_id}", response_model=ModelRoutingPolicyRead)
async def update_policy(
    policy_id: UUID,
    payload: ModelRoutingPolicyUpdate,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[RoutingService, Depends(get_routing_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> ModelRoutingPolicyRead:
    """Update an existing routing policy."""
    try:
        return await service.update_policy(organization_id, policy_id, payload)
    except RoutingPolicyNotFound as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc


@router.delete("/policies/{policy_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_policy(
    policy_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[RoutingService, Depends(get_routing_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> None:
    """Delete a routing policy."""
    try:
        await service.delete_policy(organization_id, policy_id)
    except RoutingPolicyNotFound as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc


# =============================================================================
# Policy Rules
# =============================================================================


@router.post(
    "/policies/{policy_id}/rules",
    response_model=RoutingRuleRead,
    status_code=status.HTTP_201_CREATED,
)
async def add_rule_to_policy(
    policy_id: UUID,
    payload: RoutingRuleCreate,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[RoutingService, Depends(get_routing_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> RoutingRuleRead:
    """Add a routing rule to an existing policy."""
    try:
        return await service.add_rule_to_policy(organization_id, policy_id, payload)
    except RoutingPolicyNotFound as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc


@router.put(
    "/policies/{policy_id}/rules/{rule_id}",
    response_model=RoutingRuleRead,
)
async def update_rule(
    policy_id: UUID,
    rule_id: UUID,
    payload: RoutingRuleUpdate,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[RoutingService, Depends(get_routing_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> RoutingRuleRead:
    """Update a routing rule within a policy."""
    try:
        return await service.update_rule(organization_id, policy_id, rule_id, payload)
    except (RoutingPolicyNotFound, RoutingRuleNotFound) as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc


@router.delete(
    "/policies/{policy_id}/rules/{rule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_rule(
    policy_id: UUID,
    rule_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[RoutingService, Depends(get_routing_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> None:
    """Delete a routing rule from a policy."""
    try:
        await service.delete_rule(organization_id, policy_id, rule_id)
    except (RoutingPolicyNotFound, RoutingRuleNotFound) as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc


# =============================================================================
# Routing Decision & Resolution
# =============================================================================


@router.post("/resolve", response_model=RoutingDecisionResponse)
async def resolve_route(
    payload: RoutingDecisionRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[RoutingService, Depends(get_routing_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> RoutingDecisionResponse:
    """Resolve the target model and provider for a logical role and constraints."""
    try:
        return await service.resolve_route(organization_id, payload, user_id=user.id)
    except RoutingNotConfigured as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    except PrivacyViolationError as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc
    except NoEligibleModelError as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc
    except RoutingPolicyNotFound as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc


# =============================================================================
# Routing Audit Records
# =============================================================================


@router.get("/audit-records", response_model=RoutingAuditRecordListResponse)
async def list_audit_records(
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[RoutingService, Depends(get_routing_service)],
    user: Annotated[User, Depends(get_current_user)],
    requested_role: Annotated[str | None, Query(description="Filter by role")] = None,
    policy_id: Annotated[UUID | None, Query(description="Filter by policy ID")] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> RoutingAuditRecordListResponse:
    """List model routing audit records with rationale and decision factors."""
    return await service.list_audit_records(
        organization_id,
        requested_role=requested_role,
        policy_id=policy_id,
        offset=offset,
        limit=limit,
    )
