"""Browser repository — tenant isolation at the query layer (ADR-0004)."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.browser.models import BrowserAction, BrowserSession


class BrowserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_session(self, browser_session: BrowserSession) -> BrowserSession:
        self.session.add(browser_session)
        await self.session.flush()
        return browser_session

    async def get_session(self, organization_id: UUID, session_id: UUID) -> BrowserSession | None:
        result = await self.session.execute(
            select(BrowserSession).where(
                BrowserSession.id == session_id,
                BrowserSession.organization_id == organization_id,
            )
        )
        return result.scalar_one_or_none()

    async def list_sessions(
        self, organization_id: UUID, *, limit: int = 20
    ) -> list[BrowserSession]:
        result = await self.session.execute(
            select(BrowserSession)
            .where(BrowserSession.organization_id == organization_id)
            .order_by(BrowserSession.created_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def create_action(self, action: BrowserAction) -> BrowserAction:
        self.session.add(action)
        await self.session.flush()
        return action

    async def get_action(
        self, organization_id: UUID, session_id: UUID, action_id: UUID
    ) -> BrowserAction | None:
        result = await self.session.execute(
            select(BrowserAction).where(
                BrowserAction.id == action_id,
                BrowserAction.session_id == session_id,
                BrowserAction.organization_id == organization_id,
            )
        )
        return result.scalar_one_or_none()

    async def list_actions(
        self, organization_id: UUID, session_id: UUID, *, limit: int = 100
    ) -> list[BrowserAction]:
        result = await self.session.execute(
            select(BrowserAction)
            .where(
                BrowserAction.session_id == session_id,
                BrowserAction.organization_id == organization_id,
            )
            .order_by(BrowserAction.created_at.asc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def count_actions(self, organization_id: UUID, session_id: UUID) -> int:
        result = await self.session.execute(
            select(func.count())
            .select_from(BrowserAction)
            .where(
                BrowserAction.session_id == session_id,
                BrowserAction.organization_id == organization_id,
            )
        )
        return int(result.scalar_one())

    async def count_active_sessions(self, organization_id: UUID) -> int:
        result = await self.session.execute(
            select(func.count())
            .select_from(BrowserSession)
            .where(
                BrowserSession.organization_id == organization_id,
                BrowserSession.status == "active",
            )
        )
        return int(result.scalar_one())

    async def flush(self) -> None:
        await self.session.flush()
