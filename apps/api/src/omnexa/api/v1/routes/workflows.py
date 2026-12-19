"""Workflow Automation API routes (Phase 24)."""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.workflows.deps import get_organization_id, get_workflow_service
from omnexa.domains.workflows.exceptions import (
    WorkflowAlreadyExistsError,
    WorkflowApprovalAlreadyDecidedError,
    WorkflowApprovalNotFoundError,
    WorkflowNotEnabledError,
    WorkflowNotFoundError,
    WorkflowRunNotFoundError,
)
from omnexa.domains.workflows.schemas import (
    WorkflowApprovalDecisionRequest,
    WorkflowApprovalListResponse,
    WorkflowApprovalRead,
    WorkflowDefinitionCreate,
    WorkflowDefinitionListResponse,
    WorkflowDefinitionRead,
    WorkflowDefinitionUpdate,
    WorkflowEventTriggerRequest,
    WorkflowRunListResponse,
    WorkflowRunRead,
    WorkflowRunTriggerRequest,
)
from omnexa.domains.workflows.service import WorkflowService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/workflows", tags=["Workflow Automation"])


# =============================================================================
# Workflow Definitions
# =============================================================================


@router.post(
    "/definitions",
    response_model=WorkflowDefinitionRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_definition(
    payload: WorkflowDefinitionCreate,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[WorkflowService, Depends(get_workflow_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> WorkflowDefinitionRead:
    """Create a new workflow definition."""
    try:
        return await service.create_definition(organization_id, payload)
    except WorkflowAlreadyExistsError as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc
    except Exception as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to create workflow definition",
        ) from exc


@router.get("/definitions", response_model=WorkflowDefinitionListResponse)
async def list_definitions(
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[WorkflowService, Depends(get_workflow_service)],
    user: Annotated[User, Depends(get_current_user)],
    trigger_type: Annotated[str | None, Query(description="Filter by trigger type")] = None,
    is_enabled: Annotated[bool | None, Query(description="Filter by enabled status")] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> WorkflowDefinitionListResponse:
    """List workflow definitions for an organization."""
    return await service.list_definitions(
        organization_id,
        trigger_type=trigger_type,
        is_enabled=is_enabled,
        offset=offset,
        limit=limit,
    )


@router.get("/definitions/{workflow_id}", response_model=WorkflowDefinitionRead)
async def get_definition(
    workflow_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[WorkflowService, Depends(get_workflow_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> WorkflowDefinitionRead:
    """Retrieve a workflow definition by ID."""
    try:
        return await service.get_definition(organization_id, workflow_id)
    except WorkflowNotFoundError as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc


@router.put("/definitions/{workflow_id}", response_model=WorkflowDefinitionRead)
async def update_definition(
    workflow_id: UUID,
    payload: WorkflowDefinitionUpdate,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[WorkflowService, Depends(get_workflow_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> WorkflowDefinitionRead:
    """Update an existing workflow definition."""
    try:
        return await service.update_definition(organization_id, workflow_id, payload)
    except WorkflowNotFoundError as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc
    except WorkflowAlreadyExistsError as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc
    except Exception as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to update workflow definition",
        ) from exc


@router.delete("/definitions/{workflow_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_definition(
    workflow_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[WorkflowService, Depends(get_workflow_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> None:
    """Delete a workflow definition."""
    try:
        await service.delete_definition(organization_id, workflow_id)
    except WorkflowNotFoundError as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc


# =============================================================================
# Workflow Execution & Triggers
# =============================================================================


@router.post(
    "/definitions/{workflow_id}/trigger",
    response_model=WorkflowRunRead,
    status_code=status.HTTP_201_CREATED,
)
async def trigger_workflow(
    workflow_id: UUID,
    payload: WorkflowRunTriggerRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[WorkflowService, Depends(get_workflow_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> WorkflowRunRead:
    """Trigger a workflow run manually."""
    try:
        return await service.trigger_workflow(
            organization_id, workflow_id, payload, actor_user_id=user.id
        )
    except WorkflowNotFoundError as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc
    except WorkflowNotEnabledError as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc
    except Exception as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to trigger workflow",
        ) from exc


@router.post("/events/trigger", response_model=list[WorkflowRunRead])
async def trigger_event(
    payload: WorkflowEventTriggerRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[WorkflowService, Depends(get_workflow_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> list[WorkflowRunRead]:
    """Publish an event to trigger subscribed workflows."""
    return await service.handle_event_trigger(
        organization_id=organization_id,
        event_name=payload.event_name,
        payload=payload.payload,
        sync=True,
        actor_user_id=user.id,
    )


@router.post("/schedules/evaluate", response_model=list[WorkflowRunRead])
async def evaluate_schedules(
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[WorkflowService, Depends(get_workflow_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> list[WorkflowRunRead]:
    """Evaluate and trigger schedule-based workflows."""
    return await service.evaluate_schedules(organization_id=organization_id, sync=True)


# =============================================================================
# Workflow Runs
# =============================================================================


@router.get("/runs", response_model=WorkflowRunListResponse)
async def list_runs(
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[WorkflowService, Depends(get_workflow_service)],
    user: Annotated[User, Depends(get_current_user)],
    workflow_id: Annotated[UUID | None, Query(description="Filter by workflow ID")] = None,
    status: Annotated[str | None, Query(description="Filter by status")] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> WorkflowRunListResponse:
    """List workflow runs for an organization."""
    return await service.list_runs(
        organization_id,
        workflow_id=workflow_id,
        status=status,
        offset=offset,
        limit=limit,
    )


@router.get("/runs/{run_id}", response_model=WorkflowRunRead)
async def get_run(
    run_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[WorkflowService, Depends(get_workflow_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> WorkflowRunRead:
    """Get detailed execution status of a workflow run including step runs and approvals."""
    try:
        return await service.get_run(organization_id, run_id)
    except WorkflowRunNotFoundError as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc


@router.post("/runs/{run_id}/cancel", response_model=WorkflowRunRead)
async def cancel_run(
    run_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[WorkflowService, Depends(get_workflow_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> WorkflowRunRead:
    """Cancel an active or pending workflow run."""
    try:
        return await service.cancel_run(organization_id, run_id)
    except WorkflowRunNotFoundError as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc


# =============================================================================
# Approvals
# =============================================================================


@router.get("/approvals", response_model=WorkflowApprovalListResponse)
async def list_approvals(
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[WorkflowService, Depends(get_workflow_service)],
    user: Annotated[User, Depends(get_current_user)],
    run_id: Annotated[UUID | None, Query(description="Filter by run ID")] = None,
    status: Annotated[str | None, Query(description="Filter by status")] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> WorkflowApprovalListResponse:
    """List human approval requests for workflows."""
    return await service.list_approvals(
        organization_id,
        run_id=run_id,
        status=status,
        offset=offset,
        limit=limit,
    )


@router.get("/approvals/{approval_id}", response_model=WorkflowApprovalRead)
async def get_approval(
    approval_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[WorkflowService, Depends(get_workflow_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> WorkflowApprovalRead:
    """Get details of a workflow approval request."""
    try:
        return await service.get_approval(organization_id, approval_id)
    except WorkflowApprovalNotFoundError as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc


@router.post("/approvals/{approval_id}/decide", response_model=WorkflowApprovalRead)
async def decide_approval(
    approval_id: UUID,
    payload: WorkflowApprovalDecisionRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[WorkflowService, Depends(get_workflow_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> WorkflowApprovalRead:
    """Approve or reject a pending workflow approval request."""
    try:
        return await service.decide_approval(
            organization_id=organization_id,
            approval_id=approval_id,
            payload=payload,
            actor_user_id=user.id,
            sync=True,
        )
    except WorkflowApprovalNotFoundError as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc
    except WorkflowApprovalAlreadyDecidedError as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=getattr(exc, "message", "Request could not be completed"),
        ) from exc
    except Exception as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to decide approval",
        ) from exc
