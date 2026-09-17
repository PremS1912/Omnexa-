"""Tools repository."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.agents.models import AgentDefinition, AgentRun, AgentStep
from omnexa.domains.sandbox.models import SandboxSession
from omnexa.domains.tools.models import Tool, ToolExecution


class ToolRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, tool: Tool) -> Tool:
        self.session.add(tool)
        await self.session.flush()
        return tool

    async def get_by_id(self, organization_id: UUID, tool_id: UUID) -> Tool | None:
        result = await self.session.execute(
            select(Tool).where(
                Tool.id == tool_id,
                Tool.organization_id == organization_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_by_name(self, organization_id: UUID, name: str) -> Tool | None:
        result = await self.session.execute(
            select(Tool).where(
                Tool.name == name,
                Tool.organization_id == organization_id,
            )
        )
        return result.scalar_one_or_none()

    async def list_tools(
        self,
        organization_id: UUID,
        *,
        cursor: str | None = None,
        limit: int = 20,
        enabled_only: bool = True,
    ) -> list[Tool]:
        query = (
            select(Tool)
            .where(Tool.organization_id == organization_id)
            .order_by(Tool.created_at.desc())
        )
        if enabled_only:
            query = query.where(Tool.is_enabled)
        if cursor:
            try:
                cursor_id = UUID(cursor)
                query = query.where(Tool.id < cursor_id)
            except ValueError:
                pass
        query = query.limit(limit + 1)
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def update(self, tool: Tool) -> Tool:
        await self.session.flush()
        return tool

    async def delete(self, tool: Tool) -> None:
        await self.session.delete(tool)
        await self.session.flush()

    async def create_execution(self, execution: ToolExecution) -> ToolExecution:
        self.session.add(execution)
        await self.session.flush()
        return execution

    async def get_execution(self, execution_id: UUID) -> ToolExecution | None:
        result = await self.session.execute(
            select(ToolExecution).where(ToolExecution.id == execution_id)
        )
        return result.scalar_one_or_none()

    async def list_executions(
        self, organization_id: UUID, tool_id: UUID | None = None
    ) -> list[ToolExecution]:
        query = select(ToolExecution).where(ToolExecution.organization_id == organization_id)
        if tool_id is not None:
            query = query.where(ToolExecution.tool_id == tool_id)
        query = query.order_by(ToolExecution.created_at.desc())
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def create_agent_definition(self, definition: AgentDefinition) -> AgentDefinition:
        self.session.add(definition)
        await self.session.flush()
        return definition

    async def get_agent_definition(
        self, organization_id: UUID, definition_id: UUID
    ) -> AgentDefinition | None:
        result = await self.session.execute(
            select(AgentDefinition).where(
                AgentDefinition.id == definition_id,
                AgentDefinition.organization_id == organization_id,
            )
        )
        return result.scalar_one_or_none()

    async def list_agent_definitions(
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

    async def update_agent_definition(self, definition: AgentDefinition) -> AgentDefinition:
        await self.session.flush()
        return definition

    async def create_agent_run(self, run: AgentRun) -> AgentRun:
        self.session.add(run)
        await self.session.flush()
        return run

    async def get_agent_run(self, run_id: UUID) -> AgentRun | None:
        result = await self.session.execute(select(AgentRun).where(AgentRun.id == run_id))
        return result.scalar_one_or_none()

    async def list_agent_runs(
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

    async def create_agent_step(self, step: AgentStep) -> AgentStep:
        self.session.add(step)
        await self.session.flush()
        return step

    async def get_agent_steps(self, agent_run_id: UUID) -> list[AgentStep]:
        result = await self.session.execute(
            select(AgentStep)
            .where(AgentStep.agent_run_id == agent_run_id)
            .order_by(AgentStep.step_index)
        )
        return list(result.scalars().all())

    async def create_sandbox_session(self, session: SandboxSession) -> SandboxSession:
        self.session.add(session)
        await self.session.flush()
        return session

    async def get_sandbox_session(self, session_id: UUID) -> SandboxSession | None:
        result = await self.session.execute(
            select(SandboxSession).where(SandboxSession.id == session_id)
        )
        return result.scalar_one_or_none()

    async def list_sandbox_sessions(
        self, organization_id: UUID, *, cursor: str | None = None, limit: int = 20
    ) -> list[SandboxSession]:
        query = (
            select(SandboxSession)
            .where(SandboxSession.organization_id == organization_id)
            .order_by(SandboxSession.created_at.desc())
        )
        if cursor:
            try:
                cursor_id = UUID(cursor)
                query = query.where(SandboxSession.id < cursor_id)
            except ValueError:
                pass
        query = query.limit(limit + 1)
        result = await self.session.execute(query)
        return list(result.scalars().all())
