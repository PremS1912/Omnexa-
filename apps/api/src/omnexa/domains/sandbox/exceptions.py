"""Sandbox domain exceptions."""

from typing import Any

from omnexa.core.exceptions import DomainError


class SandboxError(DomainError):
    code = "sandbox.error"
    message = "A sandbox error occurred."

    def __init__(self, **context: Any) -> None:
        super().__init__(**context)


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
