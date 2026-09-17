"""Agents domain repository."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.agents.models import AgentDefinition, AgentRun, AgentStep


class AgentRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_definition(self, definition: AgentDefinition) -> AgentDefinition:
        self.session.add(definition)
        await self.session.flush()
        return definition

    async def get_definition(
        self, organization_id: UUID, definition_id: UUID
    ) -> AgentDefinition | None:
        result = await self.session.execute(
            select(AgentDefinition).where(
                AgentDefinition.id == definition_id,
                AgentDefinition.organization_id == organization_id,
            )
        )
        return result.scalar_one_or_none()

    async def list_definitions(
        self, organization_id: UUID, *, cursor: str | None = None, limit: int = 20
    ) -> list[AgentDefinition]:
        query = (
            select(AgentDefinition)
            .where(AgentDefinition.organization_id == organization_id)
            .order_by(AgentDefinition.created_at.desc())
        )
        if cursor:
            try:
                cursor_id = UUID(cursor)
                query = query.where(AgentDefinition.id < cursor_id)
            except ValueError:
                pass
        query = query.limit(limit + 1)
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def update_definition(self, definition: AgentDefinition) -> AgentDefinition:
        await self.session.flush()
        return definition

    async def update_run(self, run: AgentRun) -> AgentRun:
        await self.session.flush()
        return run

    async def create_run(self, run: AgentRun) -> AgentRun:
        self.session.add(run)
        await self.session.flush()
        return run

    async def get_run(self, run_id: UUID) -> AgentRun | None:
        result = await self.session.execute(select(AgentRun).where(AgentRun.id == run_id))
        return result.scalar_one_or_none()

    async def list_runs(
        self, organization_id: UUID, *, cursor: str | None = None, limit: int = 20
    ) -> list[AgentRun]:
        query = (
            select(AgentRun)
            .where(AgentRun.organization_id == organization_id)
            .order_by(AgentRun.created_at.desc())
        )
        if cursor:
            try:
                cursor_id = UUID(cursor)
                query = query.where(AgentRun.id < cursor_id)
            except ValueError:
                pass
        query = query.limit(limit + 1)
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def create_step(self, step: AgentStep) -> AgentStep:
        self.session.add(step)
        await self.session.flush()
        return step

    async def get_steps(self, agent_run_id: UUID) -> list[AgentStep]:
        result = await self.session.execute(
            select(AgentStep)
            .where(AgentStep.agent_run_id == agent_run_id)
            .order_by(AgentStep.step_index)
        )
        return list(result.scalars().all())
