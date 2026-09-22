"""Sandbox domain - protocol."""

import os
import sys
from abc import ABC, abstractmethod
from typing import Any

from omnexa.domains.sandbox.exceptions import (
    SandboxError,
    SandboxNotRunning,
    SandboxTimeout,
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
    async def execute(self, session_id: str, code: str, timeout: int = 60) -> dict[str, Any]:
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
    """Development/test sandbox using subprocess isolation.

    IMPORTANT: This is NOT a secure sandbox. It provides basic isolation
    on Windows development machines only. Production must use ContainerSandboxRuntime.

    Security limitations (Windows development runtime):
    - No seccomp/namespace isolation
    - No Linux-style resource limits (cgroups, ulimit)
    - Network blocking depends on host firewall
    - Filesystem isolation depends on working directory
    - Process isolation is best-effort via subprocess
    - No guaranteed prevention of escape or privilege escalation

    This runtime is suitable for development and testing only.
    Production deployment requires ContainerSandboxRuntime (Docker-based).
    """

    _sessions: dict[str, dict[str, Any]] = {}
    _processes: dict[str, Any] = {}

    def __init__(self, max_code_size: int = 100000) -> None:
        self.max_code_size = max_code_size

    def _get_interpreter(self) -> str:
        return sys.executable

    async def create_session(
        self,
        organization_id: str,
        session_id: str | None = None,
        agent_run_id: str | None = None,
        limits: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if session_id is None:
            import uuid

            session_id = str(uuid.uuid4())
        self._sessions[session_id] = {
            "organization_id": organization_id,
            "agent_run_id": agent_run_id,
            "limits": limits or {},
            "status": "creating",
            "code": "",
            "stdout": "",
            "stderr": "",
            "exit_code": None,
        }
        return {
            "session_id": session_id,
            "status": "creating",
            "limits": limits or {},
        }

    async def execute(self, session_id: str, code: str, timeout: int = 60) -> dict[str, Any]:
        import subprocess

        if session_id not in self._sessions:
            raise SandboxNotRunning(session_id=session_id)
        session = self._sessions[session_id]
        if session["status"] != "running":
            session["status"] = "running"

        session["code"] = code[: self.max_code_size]

        interpreter = self._get_interpreter()
        env = self._build_env()

        try:
            proc = subprocess.Popen(
                [interpreter, "-c", code],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
                env=env,
            )
            self._processes[session_id] = proc

            try:
                hard_timeout = min(timeout, 300)
                stdout_bytes, stderr_bytes = proc.communicate(timeout=hard_timeout)
            except subprocess.TimeoutExpired:
                proc.kill()
                try:
                    stdout_bytes, stderr_bytes = proc.communicate(timeout=5)
                except Exception:
                    stdout_bytes = b""
                    stderr_bytes = b""
                del self._processes[session_id]
                session["status"] = "timeout"
                session["stdout"] = ""
                session["stderr"] = "Execution timed out"
                session["exit_code"] = None
                raise SandboxTimeout(session_id=session_id) from None

            del self._processes[session_id]

            stdout = self._truncate(stdout_bytes.decode("utf-8", errors="replace"))
            stderr = self._truncate(stderr_bytes.decode("utf-8", errors="replace"))

            session["stdout"] = stdout
            session["stderr"] = stderr
            session["exit_code"] = proc.returncode
            session["status"] = "completed" if proc.returncode == 0 else "failed"

        except FileNotFoundError as exc:
            session["status"] = "failed"
            session["stderr"] = f"Interpreter not found: {exc}"
            session["exit_code"] = -1
            raise SandboxError(message=f"Sandbox runtime error: {exc}") from exc
        except Exception as exc:
            if session_id in self._processes:
                try:
                    self._processes[session_id].kill()
                except Exception:
                    pass
                del self._processes[session_id]
            session["status"] = "failed"
            session["stderr"] = str(exc)
            session["exit_code"] = -1
            raise SandboxError(message=str(exc)) from exc

        return {
            "session_id": session_id,
            "status": session["status"],
            "stdout": session["stdout"],
            "stderr": session["stderr"],
            "exit_code": session["exit_code"],
        }

    def _build_env(self) -> dict[str, str]:
        python_dir = os.path.dirname(self._get_interpreter())
        current_path = os.environ.get("PATH", "")
        env = {
            "PYTHONNOUSERSITE": "1",
            "PATH": current_path,
        }
        if python_dir and python_dir not in current_path.split(os.pathsep):
            env["PATH"] = f"{python_dir}{os.pathsep}{current_path}"
        return env

    @staticmethod
    def _truncate(text: str, max_size: int = MAX_OUTPUT_SIZE) -> str:
        if len(text) > max_size:
            return text[:max_size]
        return text

    async def cancel(self, session_id: str) -> bool:
        if session_id not in self._sessions:
            return False
        proc = self._processes.get(session_id)
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except Exception:
                    proc.kill()
                    proc.wait(timeout=5)
            except Exception:
                pass
        if session_id in self._processes:
            del self._processes[session_id]
        session = self._sessions[session_id]
        session["status"] = "cancelled"
        return True

    async def destroy(self, session_id: str) -> bool:
        if session_id not in self._sessions:
            return False
        proc = self._processes.get(session_id)
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except Exception:
                pass
        del self._sessions[session_id]
        if session_id in self._processes:
            del self._processes[session_id]
        return True


class ContainerSandboxRuntime(SandboxRuntime):
    """Production sandbox using Docker containers.

    Provides full isolation per ADR-0013:
    - Separate container, non-root, no capabilities
    - Read-only root, ephemeral scratch
    - Network disabled by default
    - CPU, memory, process, file size, wall-clock limits

    Requires Docker. Requires ADR-0016 before adoption.
    """

    async def create_session(
        self,
        organization_id: str,
        session_id: str | None = None,
        agent_run_id: str | None = None,
        limits: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        raise NotImplementedError("ContainerSandboxRuntime requires Docker (ADR-0016)")

    async def execute(self, session_id: str, code: str, timeout: int = 60) -> dict[str, Any]:
        raise NotImplementedError("ContainerSandboxRuntime requires Docker (ADR-0016)")

    async def cancel(self, session_id: str) -> bool:
        raise NotImplementedError("ContainerSandboxRuntime requires Docker (ADR-0016)")

    async def destroy(self, session_id: str) -> bool:
        raise NotImplementedError("ContainerSandboxRuntime requires Docker (ADR-0016)")
