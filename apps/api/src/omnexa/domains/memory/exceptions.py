"""Memory domain exceptions (Phase 9)."""

from typing import Any

from omnexa.core.exceptions import DomainError


class MemoryError(DomainError):
    code = "memory.error"
    message = "A memory error occurred."
    status_code = 500

    def __init__(self, **context: Any) -> None:
        self.message = str(context.get("message", self.message))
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


class MemoryNotFound(MemoryError):
    """Record does not exist in the caller's organisation+user scope.

    Also returned for another tenant's/user's record and for expired
    records, so existence never leaks across scopes.
    """

    code = "memory.not_found"
    message = "Memory record not found."
    status_code = 404


class MemoryValidationFailed(MemoryError):
    code = "memory.validation_failed"
    message = "Memory record validation failed."
    status_code = 422
