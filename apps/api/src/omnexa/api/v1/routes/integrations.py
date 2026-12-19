"""Integration management, action, approval, audit, and webhook routes."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, status

from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.integrations.deps import get_integration_service, get_organization_id
from omnexa.domains.integrations.schemas import (
    ActionExecuteRequest,
    ApprovalCreate,
    ApprovalDecision,
    ApprovalResponse,
    AuditRecordResponse,
    ConnectionCreate,
    ConnectionResponse,
    IntegrationDefinitionResponse,
    OAuthStartResponse,
    WebhookResponse,
)
from omnexa.domains.integrations.service import IntegrationService, provider_availability
from omnexa.domains.integrations.webhooks import WebhookProcessor
from omnexa.domains.jobs.schemas import JobCreate, JobResponse

router = APIRouter(tags=["Integrations"])
webhook_router = APIRouter(tags=["Webhooks"])


@router.get("/integrations", response_model=list[IntegrationDefinitionResponse])
async def list_integrations(
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[IntegrationService, Depends(get_integration_service)],
) -> list[IntegrationDefinitionResponse]:
    definitions = await service.list_definitions()
    responses: list[IntegrationDefinitionResponse] = []
    for definition in definitions:
        configured, reason = provider_availability(definition.key)
        response = IntegrationDefinitionResponse.model_validate(definition)
        response.configured = configured
        response.unavailable_reason = reason
        responses.append(response)
    return responses


@router.post(
    "/integrations/{integration_key}/oauth/start",
    response_model=OAuthStartResponse,
    status_code=status.HTTP_201_CREATED,
)
async def start_oauth(
    integration_key: str,
    body: ConnectionCreate,
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[IntegrationService, Depends(get_integration_service)],
) -> OAuthStartResponse:
    organization_id = await get_organization_id(request, user, service.session)
    connection, authorization_url = await service.start_oauth(
        organization_id,
        integration_key,
        body.name,
        body.redirect_uri,
    )
    return OAuthStartResponse(connection_id=connection.id, authorization_url=authorization_url)


@router.get("/integrations/oauth/callback", response_model=ConnectionResponse)
async def oauth_callback(
    code: str,
    state: str,
    service: Annotated[IntegrationService, Depends(get_integration_service)],
) -> ConnectionResponse:
    connection = await service.complete_oauth_from_state(state, code)
    definition = await service.repository.get_definition_by_id(connection.definition_id)
    return _connection_response(connection, definition.key)


@router.get("/integrations/connections", response_model=list[ConnectionResponse])
async def list_connections(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[IntegrationService, Depends(get_integration_service)],
) -> list[Any]:
    organization_id = await get_organization_id(request, user, service.session)
    connections = await service.repository.list_connections(organization_id)
    keys = {definition.id: definition.key for definition in await service.list_definitions()}
    return [
        _connection_response(connection, keys.get(connection.definition_id, ""))
        for connection in connections
    ]


@router.get("/integrations/connections/{connection_id}", response_model=ConnectionResponse)
async def get_connection(
    connection_id: UUID,
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[IntegrationService, Depends(get_integration_service)],
) -> ConnectionResponse:
    organization_id = await get_organization_id(request, user, service.session)
    connection = await service.repository.get_connection(organization_id, connection_id)
    definition = await service.repository.get_definition_by_id(connection.definition_id)
    return _connection_response(connection, definition.key)


@router.delete("/integrations/connections/{connection_id}", response_model=ConnectionResponse)
async def revoke_connection(
    connection_id: UUID,
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[IntegrationService, Depends(get_integration_service)],
) -> ConnectionResponse:
    organization_id = await get_organization_id(request, user, service.session)
    connection = await service.revoke_connection(organization_id, connection_id)
    definition = await service.repository.get_definition_by_id(connection.definition_id)
    return _connection_response(connection, definition.key)


@router.post("/integrations/approvals", response_model=ApprovalResponse, status_code=201)
async def create_approval(
    body: ApprovalCreate,
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[IntegrationService, Depends(get_integration_service)],
) -> Any:
    return await service.create_approval(
        await get_organization_id(request, user, service.session),
        body.connection_id,
        body.action_key,
        body.arguments,
        body.expires_in_seconds,
        requested_by_user_id=user.id,
    )


@router.post("/integrations/approvals/{approval_id}", response_model=ApprovalResponse)
async def decide_approval(
    approval_id: UUID,
    body: ApprovalDecision,
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[IntegrationService, Depends(get_integration_service)],
) -> Any:
    return await service.decide_approval(
        await get_organization_id(request, user, service.session),
        approval_id,
        body.approved,
        user.id,
    )


@router.post(
    "/integrations/connections/{connection_id}/actions/{action_key}",
    response_model=JobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def enqueue_action(
    connection_id: UUID,
    action_key: str,
    body: ActionExecuteRequest,
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[IntegrationService, Depends(get_integration_service)],
) -> JobResponse:
    return await service.jobs_service.create_job(
        await get_organization_id(request, user, service.session),
        JobCreate(
            type="integration.action",
            payload={
                "connection_id": str(connection_id),
                "action_key": action_key,
                "arguments": body.arguments,
                "approval_id": str(body.approval_id) if body.approval_id else None,
                "idempotency_key": body.idempotency_key,
                "actor_user_id": str(user.id),
            },
            idempotency_key=body.idempotency_key,
        ),
    )


@router.get("/integrations/audit", response_model=list[AuditRecordResponse])
async def list_audit(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[IntegrationService, Depends(get_integration_service)],
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
) -> list[Any]:
    return await service.list_audit(
        await get_organization_id(request, user, service.session), limit
    )


@webhook_router.post("/webhooks/{integration_key}", response_model=WebhookResponse, status_code=202)
async def receive_webhook(
    integration_key: str,
    request: Request,
    service: Annotated[IntegrationService, Depends(get_integration_service)],
    connection_id: UUID | None = Query(default=None),
    x_omnexa_connection_id: str | None = Header(default=None, alias="X-Omnexa-Connection-Id"),
) -> WebhookResponse:
    raw_body = await request.body()
    selected_id = connection_id or (
        UUID(x_omnexa_connection_id) if x_omnexa_connection_id else None
    )
    if selected_id is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=400, detail="connection_id is required")
    headers = {key.lower(): value for key, value in request.headers.items()}
    connection = await service.repository.get_connection_by_id(selected_id)
    if connection is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Connection not found")
    event_id, job_status = await WebhookProcessor(service).process(
        raw_body,
        headers,
        integration_key=integration_key,
        organization_id=connection.organization_id,
        connection_id=connection.id,
        client_ip=request.client.host if request.client else "unknown",
    )
    return WebhookResponse(accepted=True, event_id=event_id, status=job_status)


def _connection_response(connection: Any, integration_key: str = "") -> ConnectionResponse:
    return ConnectionResponse(
        id=connection.id,
        organization_id=connection.organization_id,
        integration_key=integration_key,
        name=connection.name,
        status=connection.status,
        provider_account_id=connection.provider_account_id,
        scopes=connection.scopes,
        expires_at=connection.expires_at,
        created_at=connection.created_at,
        updated_at=connection.updated_at,
    )
