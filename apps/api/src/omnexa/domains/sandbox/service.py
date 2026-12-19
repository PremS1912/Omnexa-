"""Sandbox domain service."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import Settings, get_settings
from omnexa.core.uuid7 import uuid7
from omnexa.domains.sandbox.exceptions import (
    SandboxDisabled,
    SandboxError,
    SandboxSessionNotFound,
    SandboxTimeout,
)
from omnexa.domains.sandbox.isolation import SandboxLimits
from omnexa.domains.sandbox.models import SandboxSession
from omnexa.domains.sandbox.protocol import LocalProcessSandboxRuntime, SandboxRuntime
from omnexa.domains.sandbox.repository import SandboxRepository
from omnexa.domains.sandbox.schemas import (
    SandboxExecuteRequest,
    SandboxSessionCreate,
)

logger = logging.getLogger(__name__)

_RESIDUAL_RISK = (
    "Layered kernel isolation (namespaces/chroot where permitted, "
    "Landlock, seccomp, rlimits, uid drop) is not a container: a kernel "
    "exploit or a host without those mechanisms weakens it, limits are "
    "per-process (no cgroup aggregate), and the sandbox shares the host "
    "kernel. A container/VM runtime is still recommended for untrusted "
    "multi-tenant execution. See docs/security/sandbox-isolation.md."
)


class SandboxService:
    def __init__(
        self,
        session: AsyncSession,
        repo: SandboxRepository,
        runtime: SandboxRuntime | None = None,
        settings: Settings | None = None,
    ):
        self.session = session
        self.repo = repo
        self._settings = settings or get_settings()
        self._default_limits = SandboxLimits(
            cpu_seconds=self._settings.sandbox_cpu_seconds,
            memory_mb=self._settings.sandbox_memory_mb,
            disk_mb=self._settings.sandbox_disk_mb,
            wall_clock_seconds=self._settings.sandbox_wall_clock_seconds,
            max_processes=self._settings.sandbox_max_processes,
            max_files=self._settings.sandbox_max_files,
            max_output_bytes=self._settings.sandbox_max_output_bytes,
        )
        self._runtime = runtime or LocalProcessSandboxRuntime(
            default_limits=self._default_limits,
            jail_base_dir=self._settings.sandbox_jail_dir,
            require_kernel_isolation=self._settings.sandbox_require_kernel_isolation,
        )

    def _require_execution_enabled(self) -> None:
        """Fail closed: no subprocess code execution in production unless the
        operator opted in with SANDBOX_ENABLED + SANDBOX_UNSAFE_SUBPROCESS_ACK."""
        if not self._settings.sandbox_execution_allowed():
            raise SandboxDisabled()

    async def _get_owned_session(self, session_id: UUID, organization_id: UUID) -> SandboxSession:
        """Fetch a session only if it belongs to *organization_id*.

        Missing and foreign sessions are indistinguishable (404), matching
        the existing cross-organization behaviour of GET /sessions/{id}.
        """
        session = await self.repo.get_session(session_id)
        if session is None or session.organization_id != organization_id:
            raise SandboxSessionNotFound()
        return session

    async def create_session(
        self, organization_id: UUID, data: SandboxSessionCreate
    ) -> SandboxSession:
        self._require_execution_enabled()
        active = await self.repo.count_active_sessions(organization_id)
        if active >= self._settings.sandbox_max_sessions_per_org:
            raise SandboxError(
                message="Sandbox session quota reached for this organization; "
                "destroy a session first.",
                code="sandbox.quota_exceeded",
                status_code=429,
            )
        # Store the effective (clamped) limits so the DB row always
        # shows what will actually be enforced.
        effective_limits = SandboxLimits.from_mapping(
            data.resource_limits, self._default_limits
        ).to_dict()
        session = SandboxSession(
            id=uuid7(),
            organization_id=organization_id,
            code=data.code,
            resource_limits=effective_limits,
            status="creating",
        )
        await self._runtime.create_session(
            str(organization_id),
            session_id=str(session.id),
            limits=effective_limits,
        )
        return await self.repo.create_session(session)

    async def _cleanup_stuck(self, session: SandboxSession) -> SandboxSession:
        """Sessions stuck in creating/running past their wall-clock
        budget (crashed executor/restart) are marked failed, not left
        in a live-looking state forever."""
        if session.status in ("creating", "running"):
            limits = session.resource_limits or {}
            budget = int(limits.get("wall_clock_seconds") or 60) + 300
            reference = session.started_at or session.created_at
            if reference is not None:
                if reference.tzinfo is None:
                    reference = reference.replace(tzinfo=UTC)
                if datetime.now(UTC) - reference > timedelta(seconds=budget):
                    session.status = "failed"
                    session.stderr = "Session exceeded its wall-clock budget and was reaped."
                    session.finished_at = datetime.now(UTC)
                    await self.repo.update_session(session)
        return session

    async def get_session(self, session_id: UUID, organization_id: UUID) -> SandboxSession:
        return await self._cleanup_stuck(await self._get_owned_session(session_id, organization_id))

    async def list_sessions(
        self, organization_id: UUID, *, limit: int = 20
    ) -> list[SandboxSession]:
        sessions = await self.repo.list_sessions(organization_id, limit=limit)
        return [await self._cleanup_stuck(session) for session in sessions]

    async def execute(
        self,
        session_id: UUID,
        request: SandboxExecuteRequest,
        organization_id: UUID,
    ) -> dict[str, Any]:
        self._require_execution_enabled()
        session = await self._get_owned_session(session_id, organization_id)
        if session.status not in ("creating", "running"):
            raise SandboxError(
                code="sandbox.bad_state",
                message=f"Cannot execute in session with status {session.status}",
            )
        if request.code:
            session.code = request.code[:100000]
        session.status = "running"
        session.started_at = datetime.now(UTC)
        await self.repo.update_session(session)

        try:
            result = await self._runtime.execute(
                str(session_id),
                request.code,
                timeout=request.timeout,
                limits=session.resource_limits,
            )
            session.stdout = result.get("stdout", "")
            session.stderr = result.get("stderr", "")
            session.exit_code = result.get("exit_code")
            session.status = result.get("status", "completed")
            session.finished_at = datetime.now(UTC)
            await self.repo.update_session(session)
            return result
        except SandboxTimeout:
            session.status = "timeout"
            session.finished_at = datetime.now(UTC)
            await self.repo.update_session(session)
            raise
        except Exception as exc:
            logger.error(f"Sandbox execution error: {type(exc).__name__}: {exc}")
            session.status = "failed"
            session.stderr = f"{type(exc).__name__}: execution failed"
            session.finished_at = datetime.now(UTC)
            await self.repo.update_session(session)
            raise SandboxError(
                code="sandbox.execution_error", message="Sandbox execution failed"
            ) from exc

    async def cancel(self, session_id: UUID, organization_id: UUID) -> bool:
        session = await self._get_owned_session(session_id, organization_id)
        result = await self._runtime.cancel(str(session_id))
        session.status = "cancelled"
        session.finished_at = datetime.now(UTC)
        await self.repo.update_session(session)
        return result

    async def destroy(self, session_id: UUID, organization_id: UUID) -> bool:
        session = await self._get_owned_session(session_id, organization_id)
        result = await self._runtime.destroy(str(session_id))
        # Idempotent: the DB session is destroyed even when the
        # in-memory runtime no longer knows it (e.g. after a restart).
        session.status = "destroyed"
        session.finished_at = datetime.now(UTC)
        await self.repo.update_session(session)
        return result

    async def status(self) -> dict[str, Any]:
        """Gate state + isolation mechanisms actually active here.

        When execution is gated off, no probe process is spawned and
        mechanisms are reported as unprobed rather than guessed.
        """
        allowed = self._settings.sandbox_execution_allowed()
        if self._settings.is_production:
            gate_detail = "production: requires SANDBOX_ENABLED=true, SANDBOX_UNSAFE_SUBPROCESS_ACK=true and SANDBOX_REQUIRE_KERNEL_ISOLATION=true"
        elif self._settings.sandbox_enabled is False:
            gate_detail = "disabled by SANDBOX_ENABLED=false"
        else:
            gate_detail = "non-production: execution allowed unless SANDBOX_ENABLED=false"
        if allowed and isinstance(self._runtime, LocalProcessSandboxRuntime):
            isolation = await asyncio.to_thread(self._runtime.isolation_status)
        else:
            isolation = {
                name: {"active": False, "detail": "unprobed: execution is gated off"}
                for name in (
                    "process_separation",
                    "rlimits",
                    "wall_clock_timeout",
                    "output_cap",
                    "env_scrub",
                    "cwd_jail",
                    "privilege_drop",
                    "capabilities_dropped",
                    "no_new_privileges",
                    "user_namespace",
                    "network_namespace",
                    "mount_namespace_chroot",
                    "pid_namespace",
                    "landlock",
                    "seccomp",
                    "socket_wrapper",
                )
            }
        return {
            "execution_allowed": allowed,
            "production": self._settings.is_production,
            "gate_detail": gate_detail,
            "runtime": type(self._runtime).__name__,
            "require_kernel_isolation": self._settings.sandbox_require_kernel_isolation,
            "default_limits": self._default_limits.to_dict(),
            "isolation": isolation,
            "residual_risk": _RESIDUAL_RISK,
        }
