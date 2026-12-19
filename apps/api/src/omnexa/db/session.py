"""Database session management."""

from collections.abc import AsyncGenerator
from typing import Any

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from omnexa.core.config import settings

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        connect_args: dict[str, Any] = {}
        if settings.db_statement_timeout_ms > 0 and "postgresql" in settings.database_url:
            # psycopg server-side statement timeout for every connection.
            connect_args["options"] = f"-c statement_timeout={settings.db_statement_timeout_ms}"
        _engine = create_async_engine(
            settings.database_url,
            echo=settings.log_level == "debug",
            pool_pre_ping=True,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_timeout=settings.db_pool_timeout_seconds,
            pool_recycle=1800,
            connect_args=connect_args,
        )
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _session_factory


async def init_db() -> None:
    """Keep the historical hook available; database migrations are external."""


async def close_db() -> None:
    global _engine, _session_factory
    if _engine:
        await _engine.dispose()
        _engine = None
        _session_factory = None


async def get_session(request: Any = None) -> AsyncGenerator[AsyncSession, None]:
    """Request session: commit on write methods, never on GET/HEAD.

    FastAPI injects the Request; direct callers may omit it (treated as
    a write). Read-only requests roll back instead of committing, so a
    GET cannot persist incidental session state.
    """
    session_factory = get_session_factory()
    method = str(getattr(request, "method", "POST") or "POST").upper()
    async with session_factory() as session:
        try:
            yield session
            if method in ("GET", "HEAD", "OPTIONS"):
                await session.rollback()
            else:
                await session.commit()
        except Exception:
            await session.rollback()
            raise
