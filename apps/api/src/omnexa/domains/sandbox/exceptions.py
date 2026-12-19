"""Sandbox domain exceptions."""

from typing import Any

from omnexa.core.exceptions import DomainError


class SandboxError(DomainError):
    code = "sandbox.error"
    message = "A sandbox error occurred."
    status_code = 500

    def __init__(self, **context: Any) -> None:
        if "message" in context:
            self.message = str(context["message"])
        if "code" in context:
            self.code = str(context["code"])
        if "status_code" in context:
            self.status_code = int(context["status_code"])
        super().__init__(**context)

    def as_problem(self) -> dict[str, Any]:
        return {
            "type": f"https://omnexa.invalid/problems/{self.code.replace('.', '-')}",
            "title": self.message,
            "status": self.status_code,
            "code": self.code,
            "detail": self.message,
        }


class SandboxDisabled(SandboxError):
    """Code execution is gated off (production without explicit opt-in)."""

    code = "sandbox.disabled"
    message = (
        "Sandbox code execution is disabled. In production it requires "
        "SANDBOX_ENABLED=true, SANDBOX_UNSAFE_SUBPROCESS_ACK=true and SANDBOX_REQUIRE_KERNEL_ISOLATION=true "
        "(the subprocess runtime has layered kernel isolation but is "
        "not a container; see docs/security/sandbox-isolation.md)."
    )
    status_code = 503


class SandboxSessionNotFound(SandboxError):
    """Session does not exist or belongs to another organization."""

    code = "sandbox.session_not_found"
    message = "Session not found"
    status_code = 404


class SandboxTimeout(SandboxError):
    code = "sandbox.timeout"
    message = "Sandbox execution timed out."

    def __init__(self, session_id: str = "", **context: Any) -> None:
        self.session_id = session_id
        super().__init__(**context)


class SandboxCancelled(SandboxError):
    code = "sandbox.cancelled"
    message = "Sandbox execution cancelled."


class SandboxNotRunning(SandboxError):
    code = "sandbox.not_running"
    message = "Sandbox session is not running."

    def __init__(self, session_id: str = "", **context: Any) -> None:
        self.session_id = session_id
        super().__init__(**context)


class SandboxEscape(SandboxError):
    code = "sandbox.escape"
    message = "Sandbox isolation violation detected."


class SandboxCreationFailed(SandboxError):
    code = "sandbox.creation_failed"
    message = "Failed to create sandbox session."
