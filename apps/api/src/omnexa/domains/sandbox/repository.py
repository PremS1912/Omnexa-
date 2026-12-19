"""Sandbox domain repository."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.sandbox.models import SandboxSession


class SandboxRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_session(self, session: SandboxSession) -> SandboxSession:
        self.session.add(session)
        await self.session.flush()
        return session

    async def get_session(self, session_id: UUID) -> SandboxSession | None:
        result = await self.session.execute(
            select(SandboxSession).where(SandboxSession.id == session_id)
        )
        return result.scalar_one_or_none()

    async def list_sessions(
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

    async def count_active_sessions(self, organization_id: UUID) -> int:
        result = await self.session.execute(
            select(func.count())
            .select_from(SandboxSession)
            .where(
                SandboxSession.organization_id == organization_id,
                SandboxSession.status.in_(["creating", "running", "idle", "active"]),
            )
        )
        return int(result.scalar_one())

    async def update_session(self, session: SandboxSession) -> SandboxSession:
        await self.session.flush()
        return session
