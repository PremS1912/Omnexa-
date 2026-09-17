"""Sandbox domain service."""

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.uuid7 import uuid7
from omnexa.domains.sandbox.exceptions import (
    SandboxError,
    SandboxNotRunning,
    SandboxTimeout,
)
from omnexa.domains.sandbox.models import SandboxSession
from omnexa.domains.sandbox.protocol import LocalProcessSandboxRuntime, SandboxRuntime
from omnexa.domains.sandbox.repository import SandboxRepository
from omnexa.domains.sandbox.schemas import (
    SandboxExecuteRequest,
    SandboxSessionCreate,
)

logger = logging.getLogger(__name__)

_DEFAULT_LIMITS = {
    'cpu_seconds': 30,
    'memory_mb': 256,
    'disk_mb': 64,
    'wall_clock_seconds': 60,
    'max_processes': 4,
    'max_files': 100,
}


class SandboxService:
    def __init__(
        self,
        session: AsyncSession,
        repo: SandboxRepository,
        runtime: SandboxRuntime | None = None,
    ):
        self.session = session
        self.repo = repo
        self._runtime = runtime or LocalProcessSandboxRuntime()

    async def create_session(
        self, organization_id: UUID, data: SandboxSessionCreate
    ) -> SandboxSession:
        session = SandboxSession(
            id=uuid7(),
            organization_id=organization_id,
            code=data.code,
            resource_limits=data.resource_limits or _DEFAULT_LIMITS,
            status='creating',
        )
        await self._runtime.create_session(
            str(organization_id),
            session_id=str(session.id),
            limits=data.resource_limits or _DEFAULT_LIMITS,
        )
        return await self.repo.create_session(session)

    async def get_session(self, session_id: UUID) -> SandboxSession | None:
        return await self.repo.get_session(session_id)

    async def list_sessions(
        self, organization_id: UUID, *, limit: int = 20
    ) -> list[SandboxSession]:
        return await self.repo.list_sessions(organization_id, limit=limit)

    async def execute(self, session_id: UUID, request: SandboxExecuteRequest) -> dict[str, Any]:
        session = await self.repo.get_session(session_id)
        if session is None:
            raise SandboxNotRunning(session_id=str(session_id))
        if session.status not in ('creating', 'running'):
            raise SandboxError(
                code='sandbox.bad_state',
                message=f'Cannot execute in session with status {session.status}',
            )
        if request.code:
            session.code = request.code[:100000]
        session.status = 'running'
        session.started_at = datetime.now(UTC)
        await self.repo.update_session(session)

        try:
            result = await self._runtime.execute(
                str(session_id), request.code, timeout=request.timeout
            )
            session.stdout = result.get('stdout', '')
            session.stderr = result.get('stderr', '')
            session.exit_code = result.get('exit_code')
            session.status = result.get('status', 'completed')
            session.finished_at = datetime.now(UTC)
            await self.repo.update_session(session)
            return result
        except SandboxTimeout:
            session.status = 'timeout'
            session.finished_at = datetime.now(UTC)
            await self.repo.update_session(session)
            raise
        except Exception as exc:
            logger.error(f'Sandbox execution error: {type(exc).__name__}: {exc}')
            session.status = 'failed'
            session.stderr = str(exc)
            session.finished_at = datetime.now(UTC)
            await self.repo.update_session(session)
            raise SandboxError(code='sandbox.execution_error', message=str(exc)) from exc

    async def cancel(self, session_id: UUID) -> bool:
        session = await self.repo.get_session(session_id)
        if session is None:
            return False
        result = await self._runtime.cancel(str(session_id))
        session.status = 'cancelled'
        session.finished_at = datetime.now(UTC)
        await self.repo.update_session(session)
        return result

    async def destroy(self, session_id: UUID) -> bool:
        session = await self.repo.get_session(session_id)
        if session is None:
            return False
        result = await self._runtime.destroy(str(session_id))
        if result:
            session.status = 'destroyed'
            session.finished_at = datetime.now(UTC)
            await self.repo.update_session(session)
        return result
