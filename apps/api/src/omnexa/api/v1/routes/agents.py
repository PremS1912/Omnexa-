"""Agents API routes."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from starlette.requests import Request

from omnexa.domains.agents.deps import (
    get_agent_orchestrator,
    get_agents_service,
    get_organization_id,
)
from omnexa.domains.agents.models import AgentDefinition, AgentDelegation, AgentRun, AgentStep
from omnexa.domains.agents.orchestrator import AgentOrchestrator
from omnexa.domains.agents.schemas import (
    AgentDefinitionCreate,
    AgentDefinitionResponse,
    AgentDefinitionUpdate,
    AgentRunCreate,
    AgentRunResponse,
    AgentStepResponse,
    DelegateRequest,
    DelegationResponse,
    OrchestrateRequest,
    OrchestrationResponse,
    ResumeRunRequest,
)
from omnexa.domains.agents.service import AgentsService
from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User

router = APIRouter(tags=["Agents"])


@router.post("", response_model=AgentDefinitionResponse, status_code=201)
async def create_agent(
    request: Request,
    data: AgentDefinitionCreate,
    user: User = Depends(get_current_user),
    service: AgentsService = Depends(get_agents_service),
) -> AgentDefinition:
    org_id = await get_organization_id(request)
    definition = await service.create_definition(org_id, data)
    return definition


@router.get("", response_model=list[AgentDefinitionResponse])
async def list_agents(
    request: Request,
    user: User = Depends(get_current_user),
    limit: int = Query(20, ge=1, le=100),
    cursor: str | None = Query(None),
    service: AgentsService = Depends(get_agents_service),
) -> list[AgentDefinition]:
    org_id = await get_organization_id(request)
    definitions = await service.list_definitions(org_id, limit=limit)
    return definitions


@router.get("/runs", response_model=list[AgentRunResponse])
async def list_runs(
    request: Request,
    user: User = Depends(get_current_user),
    limit: int = Query(20, ge=1, le=100),
    service: AgentsService = Depends(get_agents_service),
) -> list[AgentRun]:
    org_id = await get_organization_id(request)
    runs = await service.list_runs(org_id, limit=limit)
    return runs


@router.get("/runs/{run_id}", response_model=AgentRunResponse)
async def get_run(
    run_id: uuid.UUID,
    user: User = Depends(get_current_user),
    service: AgentsService = Depends(get_agents_service),
) -> AgentRun | None:
    run = await service.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return run


@router.post("/runs/{run_id}/resume", response_model=AgentRunResponse)
async def resume_run(
    run_id: uuid.UUID,
    user: User = Depends(get_current_user),
    data: ResumeRunRequest | None = None,
    service: AgentsService = Depends(get_agents_service),
) -> AgentRun:
    run = await service.resume_run(run_id, data)
    return run


@router.post("/runs/{run_id}/cancel")
async def cancel_run(
    run_id: uuid.UUID,
    user: User = Depends(get_current_user),
    service: AgentsService = Depends(get_agents_service),
) -> dict[str, Any]:
    await service.cancel_run_safe(run_id)
    return {"cancelled": True, "run_id": str(run_id)}


@router.get("/runs/{run_id}/steps", response_model=list[AgentStepResponse])
async def get_steps(
    run_id: uuid.UUID,
    user: User = Depends(get_current_user),
    service: AgentsService = Depends(get_agents_service),
) -> list[AgentStep]:
    steps = await service.get_steps(run_id)
    return steps


@router.post("/runs/{run_id}/delegate", response_model=DelegationResponse, status_code=201)
async def delegate_run(
    run_id: uuid.UUID,
    request: Request,
    data: DelegateRequest,
    user: User = Depends(get_current_user),
    orchestrator: AgentOrchestrator = Depends(get_agent_orchestrator),
) -> AgentDelegation:
    org_id = await get_organization_id(request)
    return await orchestrator.delegate(org_id, run_id, data)


@router.post("/runs/{run_id}/orchestrate", response_model=OrchestrationResponse)
async def orchestrate_run(
    run_id: uuid.UUID,
    request: Request,
    data: OrchestrateRequest,
    user: User = Depends(get_current_user),
    orchestrator: AgentOrchestrator = Depends(get_agent_orchestrator),
) -> OrchestrationResponse:
    org_id = await get_organization_id(request)
    delegations = await orchestrator.orchestrate(org_id, run_id, data.delegations, data.mode)
    completed = sum(1 for d in delegations if d.status == "completed")
    return OrchestrationResponse(
        parent_run_id=run_id,
        mode=data.mode,
        delegations=[DelegationResponse.model_validate(d) for d in delegations],
        completed=completed,
        failed=len(delegations) - completed,
    )


@router.get("/runs/{run_id}/delegations", response_model=list[DelegationResponse])
async def list_delegations(
    run_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    orchestrator: AgentOrchestrator = Depends(get_agent_orchestrator),
) -> list[AgentDelegation]:
    org_id = await get_organization_id(request)
    return await orchestrator.list_delegations(org_id, run_id)


@router.get("/runs/{run_id}/children", response_model=list[AgentRunResponse])
async def list_children(
    run_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    orchestrator: AgentOrchestrator = Depends(get_agent_orchestrator),
) -> list[AgentRun]:
    org_id = await get_organization_id(request)
    return await orchestrator.list_children(org_id, run_id)


@router.get("/{agent_id}", response_model=AgentDefinitionResponse)
async def get_agent(
    agent_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    service: AgentsService = Depends(get_agents_service),
) -> AgentDefinition | None:
    org_id = await get_organization_id(request)
    definition = await service.get_definition(org_id, agent_id)
    if definition is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return definition


@router.patch("/{agent_id}", response_model=AgentDefinitionResponse)
async def update_agent(
    agent_id: uuid.UUID,
    request: Request,
    data: AgentDefinitionUpdate,
    user: User = Depends(get_current_user),
    service: AgentsService = Depends(get_agents_service),
) -> AgentDefinition | None:
    org_id = await get_organization_id(request)
    definition = await service.update_definition(org_id, agent_id, data)
    if definition is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return definition


@router.post("/{agent_id}/runs", response_model=AgentRunResponse, status_code=202)
async def create_run(
    agent_id: uuid.UUID,
    request: Request,
    data: AgentRunCreate,
    user: User = Depends(get_current_user),
    service: AgentsService = Depends(get_agents_service),
) -> AgentRun:
    org_id = await get_organization_id(request)
    run = await service.create_run(org_id, agent_id, data.goal or "")
    return run
