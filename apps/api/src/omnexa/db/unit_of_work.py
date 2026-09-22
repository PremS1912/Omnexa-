"""Unit of work pattern for managing database transactions."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.db.session import get_session_factory


class UnitOfWork:
    """Manages a database transaction across multiple repositories."""

    def __init__(self, session: AsyncSession):
        self._session = session
        self._committed = False

    @property
    def session(self) -> AsyncSession:
        return self._session

    async def commit(self) -> None:
        """Commit the current transaction."""
        await self._session.commit()
        self._committed = True

    async def rollback(self) -> None:
        """Rollback the current transaction."""
        await self._session.rollback()

    async def __aenter__(self) -> "UnitOfWork":
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        if exc_type is not None:
            await self.rollback()
        elif not self._committed:
            await self.commit()


@asynccontextmanager
async def get_unit_of_work() -> AsyncGenerator[UnitOfWork, None]:
    """Provide a unit of work context."""
    session_factory = get_session_factory()
    async with session_factory() as session:
        uow = UnitOfWork(session)
        async with uow:
            yield uow
