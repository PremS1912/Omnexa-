"""Sandbox domain - runtime protocol and implementations."""

import asyncio
import shutil
import subprocess
import threading
import uuid
from abc import ABC, abstractmethod
from typing import Any

from omnexa.domains.sandbox.exceptions import SandboxError, SandboxNotRunning
from omnexa.domains.sandbox.isolation import (
    MAX_CODE_SIZE,
    MAX_WALL_CLOCK_SECONDS,
    SandboxLimits,
    probe_isolation,
    run_isolated,
    terminate_process_group,
)

MAX_OUTPUT_SIZE = 1_000_000


class SandboxRuntime(ABC):
    """Abstract interface for sandboxed code execution."""

    @abstractmethod
    async def create_session(
        self,
        organization_id: str,
        session_id: str | None = None,
        agent_run_id: str | None = None,
        limits: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Create a sandbox session. Returns session info with session_id."""
        ...

    @abstractmethod
    async def execute(
        self,
        session_id: str,
        code: str,
        timeout: int = 60,
        limits: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Execute code in a sandbox session. Returns execution result."""
        ...

    @abstractmethod
    async def cancel(self, session_id: str) -> bool:
        """Cancel a running sandbox session."""
        ...

    @abstractmethod
    async def destroy(self, session_id: str) -> bool:
        """Destroy a sandbox session and free resources."""
        ...


class LocalProcessSandboxRuntime(SandboxRuntime):
    """Subprocess sandbox with layered kernel isolation (no Docker).

    Every execution runs in a fresh ``python -I -S`` interpreter
    (stdlib only) under the isolation stack in
    ``omnexa.domains.sandbox.isolation`` / ``bootstrap``: namespaces +
    chroot when permitted, per-session uid drop when the API runs as
    root, Landlock, seccomp-bpf, rlimits, scrubbed environment,
    per-session cwd jail, capped output, and process-group kill on
    timeout/cancel. The result of every execution carries the
    mechanism report the bootstrap actually applied on this host —
    mechanisms that could not be applied are reported inactive, never
    claimed.

    This is still not a container: a kernel exploit, or a host where
    neither namespaces nor Landlock nor seccomp are available, leaves
    only process separation + rlimits + the Python socket guard. For
    untrusted multi-tenant execution a container/VM runtime remains
    the recommendation (docs/security/sandbox-isolation.md), which is
    why production execution stays behind SANDBOX_ENABLED +
    SANDBOX_UNSAFE_SUBPROCESS_ACK.
    """

    # Class-level registry: the service (and therefore a runtime
    # instance) is constructed per request, so session state must
    # outlive any single instance. Guarded by _registry_lock.
    _sessions: dict[str, dict[str, Any]] = {}
    _processes: dict[str, subprocess.Popen[bytes]] = {}
    _registry_lock = threading.Lock()

    def __init__(
        self,
        max_code_size: int = MAX_CODE_SIZE,
        *,
        default_limits: SandboxLimits | None = None,
        jail_base_dir: str = "",
        require_kernel_isolation: bool = False,
    ) -> None:
        self.max_code_size = max_code_size
        self._default_limits = default_limits or SandboxLimits()
        self._jail_base_dir = jail_base_dir
        self._require_kernel_isolation = require_kernel_isolation

    async def create_session(
        self,
        organization_id: str,
        session_id: str | None = None,
        agent_run_id: str | None = None,
        limits: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if session_id is None:
            session_id = str(uuid.uuid4())
        effective = SandboxLimits.from_mapping(limits, self._default_limits)
        with self._registry_lock:
            self._sessions[session_id] = {
                "organization_id": organization_id,
                "agent_run_id": agent_run_id,
                "limits": effective,
                "status": "creating",
                "code": "",
                "stdout": "",
                "stderr": "",
                "exit_code": None,
                "executing": False,
                "cancelled": False,
            }
        return {
            "session_id": session_id,
            "status": "creating",
            "limits": effective.to_dict(),
        }

    async def execute(
        self,
        session_id: str,
        code: str,
        timeout: int = 60,
        limits: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if len(code) > self.max_code_size:
            raise SandboxError(
                code="sandbox.code_too_large",
                message=f"Code exceeds the {self.max_code_size} character limit.",
                status_code=413,
            )
        with self._registry_lock:
            session = self._sessions.get(session_id)
            if session is None and limits is not None:
                # Runtime state is in-memory; after an API restart the
                # DB session (and its limits) is the source of truth,
                # so recreate the runtime session on demand.
                session = {
                    "organization_id": "",
                    "agent_run_id": None,
                    "limits": SandboxLimits.from_mapping(limits, self._default_limits),
                    "status": "creating",
                    "code": "",
                    "stdout": "",
                    "stderr": "",
                    "exit_code": None,
                    "executing": False,
                    "cancelled": False,
                }
                self._sessions[session_id] = session
            if session is None:
                raise SandboxNotRunning(session_id=session_id)
            if session["executing"]:
                raise SandboxError(
                    code="sandbox.already_running",
                    message="Session already has a running execution.",
                    status_code=409,
                )
            session["executing"] = True
            session["cancelled"] = False
            session["status"] = "running"
            session["code"] = code
            effective_limits: SandboxLimits = session["limits"]

        wall_clock = max(
            1,
            min(timeout, effective_limits.wall_clock_seconds, MAX_WALL_CLOCK_SECONDS),
        )

        def _on_spawn(proc: subprocess.Popen[bytes]) -> None:
            with self._registry_lock:
                self._processes[session_id] = proc

        def _is_cancelled() -> bool:
            with self._registry_lock:
                current = self._sessions.get(session_id)
                return bool(current and current["cancelled"])

        try:
            result = await asyncio.to_thread(
                run_isolated,
                session_id=session_id,
                code=code,
                limits=effective_limits,
                wall_clock_seconds=wall_clock,
                jail_base_dir=self._jail_base_dir,
                require_kernel_isolation=self._require_kernel_isolation,
                on_spawn=_on_spawn,
                is_cancelled=_is_cancelled,
            )
        finally:
            with self._registry_lock:
                self._processes.pop(session_id, None)
                current = self._sessions.get(session_id)
                if current is not None:
                    current["executing"] = False

        with self._registry_lock:
            current = self._sessions.get(session_id)
            if current is not None:
                current["status"] = result["status"]
                current["stdout"] = result["stdout"]
                current["stderr"] = result["stderr"]
                current["exit_code"] = result["exit_code"]
        return {"session_id": session_id, **result}

    async def cancel(self, session_id: str) -> bool:
        with self._registry_lock:
            session = self._sessions.get(session_id)
            if session is None:
                return False
            session["cancelled"] = True
            session["status"] = "cancelled"
            proc = self._processes.get(session_id)
        if proc is not None and proc.poll() is None:
            await asyncio.to_thread(terminate_process_group, proc)
        return True

    async def destroy(self, session_id: str) -> bool:
        with self._registry_lock:
            session = self._sessions.pop(session_id, None)
            proc = self._processes.get(session_id)
            if session is not None:
                session["cancelled"] = True
        if session is None:
            return False
        if proc is not None and proc.poll() is None:
            await asyncio.to_thread(terminate_process_group, proc)
        return True

    def isolation_status(self) -> dict[str, dict[str, Any]]:
        """Mechanisms active on this host, probed by a real trivial run."""
        return probe_isolation(
            self._default_limits,
            jail_base_dir=self._jail_base_dir,
            require_kernel_isolation=self._require_kernel_isolation,
        )


class ContainerSandboxRuntime(SandboxRuntime):
    """Container sandbox runtime (not provisioned in this deployment).

    Detects the Docker CLI so the failure is precise: no Docker binary,
    or Docker present but the container executor not enabled (ADR-0016
    adoption pending). Either way it raises a typed 503 SandboxError —
    never a bare NotImplementedError and never a fake success.
    """

    def __init__(self, docker_binary: str | None = None) -> None:
        self._docker_binary = docker_binary or shutil.which("docker")

    @property
    def docker_available(self) -> bool:
        return self._docker_binary is not None

    def _unavailable(self) -> SandboxError:
        if not self.docker_available:
            detail = (
                "Container sandbox runtime is unavailable: no Docker CLI "
                "found on this host. Use the gated subprocess runtime or "
                "provision Docker (ADR-0016)."
            )
        else:
            detail = (
                "Container sandbox runtime is not enabled in this "
                "deployment (Docker CLI detected, executor not adopted; "
                "ADR-0016). No code was executed."
            )
        return SandboxError(code="sandbox.container_unavailable", message=detail, status_code=503)

    async def create_session(
        self,
        organization_id: str,
        session_id: str | None = None,
        agent_run_id: str | None = None,
        limits: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        raise self._unavailable()

    async def execute(
        self,
        session_id: str,
        code: str,
        timeout: int = 60,
        limits: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        raise self._unavailable()

    async def cancel(self, session_id: str) -> bool:
        raise self._unavailable()

    async def destroy(self, session_id: str) -> bool:
        raise self._unavailable()
