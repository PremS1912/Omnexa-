"""Conversation domain dependencies."""

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.db.session import get_session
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
