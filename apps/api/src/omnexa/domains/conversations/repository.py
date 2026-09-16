"""Conversation domain repositories."""

import json
from typing import Any
from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.conversations.models import Conversation, Message, Project


class ProjectRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, project: Project) -> Project:
        self.session.add(project)
        await self.session.flush()
        return project

    async def get_by_id(self, project_id: UUID) -> Project | None:
        result = await self.session.execute(select(Project).where(Project.id == project_id))
        return result.scalar_one_or_none()

    async def list_by_organization(
        self, organization_id: UUID, *, cursor: UUID | None = None, limit: int = 20
    ) -> list[Project]:
        query: Select[tuple[Project]] = select(Project).where(
            Project.organization_id == organization_id
        )
        if cursor:
            query = query.where(Project.id < cursor)
        query = query.order_by(Project.created_at.desc()).limit(limit + 1)
        result = await self.session.execute(query)
        return list(result.scalars().all())


class ConversationRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, conversation: Conversation) -> Conversation:
        self.session.add(conversation)
        await self.session.flush()
        return conversation

    async def get_by_id(self, conversation_id: UUID) -> Conversation | None:
        result = await self.session.execute(
            select(Conversation).where(Conversation.id == conversation_id)
        )
        return result.scalar_one_or_none()

    async def list_by_organization(
        self,
        organization_id: UUID,
        *,
        cursor: UUID | None = None,
        limit: int = 20,
        project_id: UUID | None = None,
    ) -> list[Conversation]:
        query: Select[tuple[Conversation]] = select(Conversation).where(
            Conversation.organization_id == organization_id
        )
        if project_id:
            query = query.where(Conversation.project_id == project_id)
        if cursor:
            query = query.where(Conversation.id < cursor)
        query = query.order_by(Conversation.created_at.desc()).limit(limit + 1)
        result = await self.session.execute(query)
        return list(result.scalars().all())


class MessageRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, message: Message) -> Message:
        self.session.add(message)
        await self.session.flush()
        return message

    async def get_by_id(self, message_id: UUID) -> Message | None:
        result = await self.session.execute(select(Message).where(Message.id == message_id))
        return result.scalar_one_or_none()

    async def list_by_conversation(
        self, conversation_id: UUID, *, cursor: UUID | None = None, limit: int = 50
    ) -> list[Message]:
        query: Select[tuple[Message]] = select(Message).where(
            Message.conversation_id == conversation_id
        )
        if cursor:
            query = query.where(Message.id < cursor)
        query = query.order_by(Message.created_at.asc()).limit(limit + 1)
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def list_by_organization(
        self,
        organization_id: UUID,
        *,
        cursor: UUID | None = None,
        limit: int = 50,
        conversation_id: UUID | None = None,
    ) -> list[Message]:
        query: Select[tuple[Message]] = select(Message).where(
            Message.organization_id == organization_id
        )
        if conversation_id:
            query = query.where(Message.conversation_id == conversation_id)
        if cursor:
            query = query.where(Message.id < cursor)
        query = query.order_by(Message.created_at.desc()).limit(limit + 1)
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def update_metadata(self, message_id: UUID, metadata: dict[str, Any]) -> Message | None:
        message = await self.get_by_id(message_id)
        if message is None:
            return None
        message.metadata_json = json.dumps(metadata) if metadata else None
        await self.session.flush()
        return message
