"""Conversation domain dependencies."""

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from omnexa.db.session import get_session, get_session_factory
from omnexa.domains.ai_gateway.service import build_gateway_service
from omnexa.domains.auth.deps import get_member_organization_id
from omnexa.domains.conversations.chat import ChatService
from omnexa.domains.conversations.service import (
    ConversationService,
    MessageService,
    ProjectService,
)


def get_project_service(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ProjectService:
    return ProjectService(session)


def get_conversation_service(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ConversationService:
    return ConversationService(session)


def get_message_service(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> MessageService:
    return MessageService(session)


def get_chat_service(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ChatService:
    """P4 reply generation on the request session, real gateway wiring."""
    return ChatService(build_gateway_service(), session=session, routing_role="reasoning")


def get_chat_session_factory() -> async_sessionmaker[AsyncSession]:
    """Session factory for P6 streaming persistence (own short sessions,
    so response cancellation cannot roll persisted rows back)."""
    return get_session_factory()


def get_stream_chat_service(
    session_factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_chat_session_factory)],
) -> ChatService:
    return ChatService(
        build_gateway_service(), session_factory=session_factory, routing_role="reasoning"
    )


get_organization_id = get_member_organization_id
