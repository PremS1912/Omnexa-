"""Browser domain exceptions (Phase 15).

Every failure is explicit and typed: a disabled or unavailable browser
runtime is a gated error, never a fake success (ADR-0022).
"""

from typing import Any

from omnexa.core.exceptions import DomainError


class BrowserError(DomainError):
    code = "browser.error"
    message = "A browser error occurred."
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


class BrowserDisabled(BrowserError):
    code = "browser.disabled"
    message = "Browser automation is disabled (set BROWSER_ENABLED=true to enable)."
    status_code = 503


class BrowserDriverUnavailable(BrowserError):
    code = "browser.driver_unavailable"
    message = "Browser driver is unavailable in the runner process."
    status_code = 503


class BrowserSessionNotFound(BrowserError):
    code = "browser.session_not_found"
    message = "Browser session not found."
    status_code = 404


class BrowserActionNotFound(BrowserError):
    code = "browser.action_not_found"
    message = "Browser action not found."
    status_code = 404


class BrowserSessionClosed(BrowserError):
    code = "browser.session_closed"
    message = "Browser session is closed."
    status_code = 409


class BrowserActionNotPending(BrowserError):
    code = "browser.action_not_pending"
    message = "Browser action is not awaiting approval."
    status_code = 409


class BrowserApprovalRequired(BrowserError):
    code = "browser.approval_required"
    message = "Approval is required for this browser action."
    status_code = 428


class BrowserUrlBlocked(BrowserError):
    code = "browser.url_blocked"
    message = "Browser URL is not allowed."
    status_code = 422


class BrowserValidationFailed(BrowserError):
    code = "browser.validation_failed"
    message = "Browser action validation failed."
    status_code = 422


class BrowserDriverError(BrowserError):
    code = "browser.driver_error"
    message = "Browser driver failed to perform the action."
    status_code = 502


class BrowserTimeout(BrowserError):
    code = "browser.timeout"
    message = "Browser action timed out."
    status_code = 504
