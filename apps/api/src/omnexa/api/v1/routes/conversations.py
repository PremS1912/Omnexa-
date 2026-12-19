"""Conversations routes - projects, conversations, messages."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel
from starlette.responses import StreamingResponse

from omnexa.domains.ai_gateway.exceptions import (
    GatewayNotImplemented,
    ProviderNotConfigured,
)
from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.conversations.chat import ChatService
from omnexa.domains.conversations.deps import (
    get_chat_service,
    get_conversation_service,
    get_message_service,
    get_project_service,
    get_stream_chat_service,
)
from omnexa.domains.conversations.exceptions import ConversationNotFound
from omnexa.domains.conversations.schemas import (
    ConversationCreate,
    ConversationResponse,
    MessageCreate,
    MessageResponse,
    ProjectCreate,
    ProjectResponse,
)
from omnexa.domains.conversations.service import (
    ConversationService,
    MessageService,
    ProjectService,
)

projects_router = APIRouter(tags=["Projects"])
conversations_router = APIRouter(tags=["Conversations"])
messages_router = APIRouter(tags=["Messages"])


class ProjectListResponse(BaseModel):
    items: list[ProjectResponse]
    next_cursor: str | None = None
    has_more: bool


class ConversationListResponse(BaseModel):
    items: list[ConversationResponse]
    next_cursor: str | None = None
    has_more: bool


class MessageListResponse(BaseModel):
    items: list[MessageResponse]
    next_cursor: str | None = None
    has_more: bool


# ---------------------------------------------------------------------------
# Projects
# ---------------------------------------------------------------------------


@projects_router.post("", status_code=status.HTTP_201_CREATED)
async def create_project(
    request: Request,
    body: ProjectCreate,
    user: User = Depends(get_current_user),
    service: ProjectService = Depends(get_project_service),
) -> ProjectResponse:
    org_id = getattr(request.state, "organization_id", None)
    if org_id is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    return await service.create(
        organization_id=uuid.UUID(str(org_id)),
        project_create=body,
    )


@projects_router.get("", response_model=ProjectListResponse)
async def list_projects(
    request: Request,
    cursor: str | None = Query(None, description="Pagination cursor"),
    limit: int = Query(20, ge=1, le=100, description="Maximum items to return"),
    user: User = Depends(get_current_user),
    service: ProjectService = Depends(get_project_service),
) -> ProjectListResponse:
    org_id = getattr(request.state, "organization_id", None)
    if org_id is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    projects = await service.list_by_organization(
        organization_id=uuid.UUID(str(org_id)),
        cursor=uuid.UUID(cursor) if cursor else None,
        limit=limit,
    )
    has_more = len(projects) > limit
    if has_more:
        projects = projects[:limit]
    return ProjectListResponse(
        items=projects,
        next_cursor=str(projects[-1].id) if projects and has_more else None,
        has_more=has_more,
    )


@projects_router.get("/{project_id}")
async def get_project(
    request: Request,
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    service: ProjectService = Depends(get_project_service),
) -> ProjectResponse:
    org_id = getattr(request.state, "organization_id", None)
    if org_id is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    project = await service.get_by_id(project_id)
    if project is None or str(project.organization_id) != str(org_id):
        # Tenant check (same as conversations/messages): another
        # organization's project is indistinguishable from missing.
        raise HTTPException(status_code=404, detail="Project not found")
    return project


# ---------------------------------------------------------------------------
# Conversations
# ---------------------------------------------------------------------------


@conversations_router.post("", status_code=status.HTTP_201_CREATED)
async def create_conversation(
    request: Request,
    body: ConversationCreate,
    user: User = Depends(get_current_user),
    service: ConversationService = Depends(get_conversation_service),
) -> ConversationResponse:
    org_id = getattr(request.state, "organization_id", None)
    if org_id is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    return await service.create(
        organization_id=uuid.UUID(str(org_id)),
        conversation_create=body,
    )


@conversations_router.get("", response_model=ConversationListResponse)
async def list_conversations(
    request: Request,
    cursor: str | None = Query(None, description="Pagination cursor"),
    limit: int = Query(20, ge=1, le=100, description="Maximum items to return"),
    project_id: uuid.UUID | None = Query(None, description="Filter by project"),
    user: User = Depends(get_current_user),
    service: ConversationService = Depends(get_conversation_service),
) -> ConversationListResponse:
    org_id = getattr(request.state, "organization_id", None)
    if org_id is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    conversations = await service.list_by_organization(
        organization_id=uuid.UUID(str(org_id)),
        cursor=uuid.UUID(cursor) if cursor else None,
        limit=limit,
        project_id=project_id,
    )
    has_more = len(conversations) > limit
    if has_more:
        conversations = conversations[:limit]
    return ConversationListResponse(
        items=conversations,
        next_cursor=str(conversations[-1].id) if conversations and has_more else None,
        has_more=has_more,
    )


@conversations_router.get("/{conversation_id}")
async def get_conversation(
    request: Request,
    conversation_id: uuid.UUID,
    user: User = Depends(get_current_user),
    service: ConversationService = Depends(get_conversation_service),
) -> ConversationResponse:
    org_id = getattr(request.state, "organization_id", None)
    if org_id is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    conversation = await service.get_by_id(conversation_id)
    if conversation is None or str(conversation.organization_id) != str(org_id):
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conversation


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------


@messages_router.post("", status_code=status.HTTP_201_CREATED)
async def create_message(
    request: Request,
    body: MessageCreate,
    user: User = Depends(get_current_user),
    service: ChatService = Depends(get_chat_service),
) -> MessageResponse:
    """Persist a message; a user message generates a real gateway reply.

    The response is the user message plus ``reply``/``reply_status``:
    ``complete`` with the persisted assistant message, or the honest
    ``unavailable`` (production without a configured provider) /
    ``failed`` state — never a fabricated reply.
    """
    org_id = getattr(request.state, "organization_id", None)
    if org_id is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    try:
        return await service.create_message_with_reply(
            organization_id=uuid.UUID(str(org_id)),
            body=body,
        )
    except ConversationNotFound as exc:
        raise HTTPException(status_code=404, detail="Conversation not found") from exc


@messages_router.get("", response_model=MessageListResponse)
async def list_messages(
    request: Request,
    conversation_id: uuid.UUID | None = Query(None, description="Filter by conversation"),
    cursor: str | None = Query(None, description="Pagination cursor"),
    limit: int = Query(50, ge=1, le=200, description="Maximum items to return"),
    user: User = Depends(get_current_user),
    service: MessageService = Depends(get_message_service),
) -> MessageListResponse:
    org_id = getattr(request.state, "organization_id", None)
    if org_id is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    messages = await service.list_by_organization(
        organization_id=uuid.UUID(str(org_id)),
        conversation_id=conversation_id,
        cursor=uuid.UUID(cursor) if cursor else None,
        limit=limit,
    )
    has_more = len(messages) > limit
    if has_more:
        messages = messages[:limit]
    return MessageListResponse(
        items=messages,
        next_cursor=str(messages[-1].id) if messages and has_more else None,
        has_more=has_more,
    )


@messages_router.get("/{message_id}")
async def get_message(
    request: Request,
    message_id: uuid.UUID,
    user: User = Depends(get_current_user),
    service: MessageService = Depends(get_message_service),
) -> MessageResponse:
    org_id = getattr(request.state, "organization_id", None)
    if org_id is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    message = await service.get_by_id(message_id)
    if message is None or str(message.organization_id) != str(org_id):
        raise HTTPException(status_code=404, detail="Message not found")
    return message


# ---------------------------------------------------------------------------
# SSE Chat Stream (P6)
# ---------------------------------------------------------------------------


@conversations_router.post("/chat/stream")
async def chat_stream(
    request: Request,
    body: MessageCreate,
    user: User = Depends(get_current_user),
    service: ChatService = Depends(get_stream_chat_service),
) -> StreamingResponse:
    """SSE streaming chat with persistence (P6).

    The user message and an assistant placeholder are committed before
    the first frame; completion, provider error, client disconnect and
    cancellation all persist the (partial) assistant content with an
    honest ``stream_status`` marker. Production without a configured
    real provider fails closed with 503 before anything is written.
    Events: ``start`` / ``delta`` / ``done`` / ``cancelled`` / ``error``,
    each a JSON ``data:`` frame carrying conversation/message ids.
    """
    org_id = getattr(request.state, "organization_id", None)
    if org_id is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    if body.role != "user" or not (body.content or "").strip():
        raise HTTPException(
            status_code=422,
            detail="Streaming chat requires a non-empty user message.",
        )
    try:
        prepared = await service.prepare_stream(uuid.UUID(str(org_id)), body)
    except ProviderNotConfigured as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    except GatewayNotImplemented as exc:
        raise HTTPException(status_code=404, detail=exc.message) from exc
    except ConversationNotFound as exc:
        raise HTTPException(status_code=404, detail="Conversation not found") from exc

    return StreamingResponse(
        service.stream_events(prepared, is_disconnected=request.is_disconnected),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
