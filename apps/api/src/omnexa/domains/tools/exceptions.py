"""Tools domain exceptions."""

from typing import Any

from omnexa.core.exceptions import DomainError


class ToolError(DomainError):
    code = "tool.error"
    message = "A tool error occurred."

    def __init__(self, **context: Any) -> None:
        super().__init__(**context)


class ToolNotFound(ToolError):
    code = "tool.not_found"
    message = "Tool not found."


class ToolNotRegistered(ToolError):
    code = "tool.not_registered"
    message = "Tool is not registered."


class ToolDisabled(ToolError):
    code = "tool.disabled"
    message = "Tool is disabled."


class ToolNotEnabled(ToolError):
    code = "tool.not_enabled"
    message = "Tool is not enabled."


class ToolValidationFailed(ToolError):
    code = "tool.validation_failed"
    message = "Tool input validation failed."


class ToolPermissionDenied(ToolError):
    code = "tool.permission_denied"
    message = "Actor does not have permission to execute this tool."


class ToolApprovalRequired(ToolError):
    code = "tool.approval_required"
    message = "Approval required for this tool."


class ToolApprovalDenied(ToolError):
    code = "tool.approval_denied"
    message = "Tool approval denied."


class ToolAlreadyExists(ToolError):
    code = "tool.duplicate"
    message = "Tool name already exists."


class ToolExecutionTimeout(ToolError):
    code = "tool.timeout"
    message = "Tool execution timed out."


class ToolRequiresSandbox(ToolError):
    code = "tool.requires_sandbox"
    message = "code.run_python requires a sandbox session."


class ToolRequiresBrowserSession(ToolError):
    code = "tool.requires_browser_session"
    message = "browser.* tools require a browser session via /api/v1/browser."


class ToolNotImplemented(ToolError):
    code = "tool.not_implemented"
    message = "This tool has no real implementation and cannot execute."


class ToolExecutionCancelled(ToolError):
    code = "tool.cancelled"
    message = "Tool execution cancelled."


class AgentError(DomainError):
    code = "agent.error"
    message = "An agent error occurred."


class AgentNotFound(AgentError):
    code = "agent.not_found"
    message = "Agent definition not found."


class AgentRunNotFound(AgentError):
    code = "agent.run_not_found"
    message = "Agent run not found."


class BudgetExhausted(AgentError):
    code = "agent.budget_exhausted"
    message = "Agent budget exhausted."


class AgentStepFailed(AgentError):
    code = "agent.step_failed"
    message = "Agent step failed."


class SandboxError(DomainError):
    code = "sandbox.error"
    message = "A sandbox error occurred."


class SandboxTimeout(SandboxError):
    code = "sandbox.timeout"
    message = "Sandbox execution timed out."


class SandboxCancelled(SandboxError):
    code = "sandbox.cancelled"
    message = "Sandbox execution cancelled."


class SandboxEscape(SandboxError):
    code = "sandbox.escape"
    message = "Sandbox isolation violation."


class SandboxNotRunning(SandboxError):
    code = "sandbox.not_running"
    message = "Sandbox session is not running."
