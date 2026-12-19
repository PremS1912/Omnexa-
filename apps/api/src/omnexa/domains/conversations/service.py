"""Conversation domain services."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.conversations.exceptions import (
    ConversationNotFound,
    InvalidMessageRole,
)
from omnexa.domains.conversations.models import (
    Conversation,
    Message,
    Project,
)
from omnexa.domains.conversations.repository import (
    ConversationRepository,
    MessageRepository,
    ProjectRepository,
)
from omnexa.domains.conversations.schemas import (
    ConversationCreate,
    ConversationResponse,
    MessageCreate,
    MessageResponse,
    ProjectCreate,
    ProjectResponse,
)


class ProjectService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.repository = ProjectRepository(session)

    async def create(self, organization_id: UUID, project_create: ProjectCreate) -> ProjectResponse:
        project = Project(
            organization_id=organization_id,
            name=project_create.name,
            description=project_create.description,
        )
        created = await self.repository.create(project)
        return ProjectResponse.model_validate(created)

    async def get_by_id(self, project_id: UUID) -> ProjectResponse | None:
        project = await self.repository.get_by_id(project_id)
        if project is None:
            return None
        return ProjectResponse.model_validate(project)

    async def list_by_organization(
        self,
        organization_id: UUID,
        *,
        cursor: UUID | None = None,
        limit: int = 20,
    ) -> list[ProjectResponse]:
        projects = await self.repository.list_by_organization(
            organization_id=organization_id,
            cursor=cursor,
            limit=limit,
        )
        return [ProjectResponse.model_validate(p) for p in projects]


class ConversationService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.repository = ConversationRepository(session)

    async def create(
        self, organization_id: UUID, conversation_create: ConversationCreate
    ) -> ConversationResponse:
        if conversation_create.project_id is not None:
            project = await ProjectRepository(self.session).get_by_id(
                conversation_create.project_id
            )
            if project is None or project.organization_id != organization_id:
                # Indistinguishable from a missing project.
                from omnexa.domains.conversations.exceptions import ProjectNotFound

                raise ProjectNotFound()
        conversation = Conversation(
            project_id=conversation_create.project_id,
            organization_id=organization_id,
            title=conversation_create.title,
        )
        created = await self.repository.create(conversation)
        return ConversationResponse.model_validate(created)

    async def get_by_id(self, conversation_id: UUID) -> ConversationResponse | None:
        conversation = await self.repository.get_by_id(conversation_id)
        if conversation is None:
            return None
        return ConversationResponse.model_validate(conversation)

    async def list_by_organization(
        self,
        organization_id: UUID,
        *,
        cursor: UUID | None = None,
        limit: int = 20,
        project_id: UUID | None = None,
    ) -> list[ConversationResponse]:
        conversations = await self.repository.list_by_organization(
            organization_id=organization_id,
            cursor=cursor,
            limit=limit,
            project_id=project_id,
        )
        return [ConversationResponse.model_validate(c) for c in conversations]


class MessageService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.repository = MessageRepository(session)

    async def create(self, organization_id: UUID, message_create: MessageCreate) -> MessageResponse:
        if message_create.role != "user":
            raise InvalidMessageRole()
        conversation = await ConversationRepository(self.repository.session).get_by_id(
            message_create.conversation_id
        )
        if conversation is None or conversation.organization_id != organization_id:
            raise ConversationNotFound()

        message = Message(
            conversation_id=message_create.conversation_id,
            organization_id=organization_id,
            role=message_create.role,
            content=message_create.content,
            model=message_create.model,
            provider=message_create.provider,
            usage_prompt_tokens=message_create.usage_prompt_tokens,
            usage_completion_tokens=message_create.usage_completion_tokens,
            usage_total_tokens=message_create.usage_total_tokens,
        )
        if message_create.metadata:
            message.metadata_json = dict(message_create.metadata)

        created = await self.repository.create(message)
        return MessageResponse.model_validate(created)

    async def get_by_id(self, message_id: UUID) -> MessageResponse | None:
        message = await self.repository.get_by_id(message_id)
        if message is None:
            return None
        return MessageResponse.model_validate(message)

    async def list_by_conversation(
        self,
        conversation_id: UUID,
        *,
        cursor: UUID | None = None,
        limit: int = 50,
    ) -> list[MessageResponse]:
        messages = await self.repository.list_by_conversation(
            conversation_id=conversation_id,
            cursor=cursor,
            limit=limit,
        )
        return [MessageResponse.model_validate(m) for m in messages]

    async def list_by_organization(
        self,
        organization_id: UUID,
        *,
        cursor: UUID | None = None,
        limit: int = 50,
        conversation_id: UUID | None = None,
    ) -> list[MessageResponse]:
        messages = await self.repository.list_by_organization(
            organization_id=organization_id,
            cursor=cursor,
            limit=limit,
            conversation_id=conversation_id,
        )
        return [MessageResponse.model_validate(m) for m in messages]

    async def update_usage(
        self,
        message_id: UUID,
        *,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
        total_tokens: int | None = None,
    ) -> MessageResponse | None:
        message = await self.repository.get_by_id(message_id)
        if message is None:
            return None
        if prompt_tokens is not None:
            message.usage_prompt_tokens = prompt_tokens
        if completion_tokens is not None:
            message.usage_completion_tokens = completion_tokens
        if total_tokens is not None:
            message.usage_total_tokens = total_tokens
        await self.repository.session.flush()
        return MessageResponse.model_validate(message)
