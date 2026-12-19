"""Tools domain exceptions."""

from typing import Any

from omnexa.core.exceptions import DomainError


class AgentError(DomainError):
    code = "agent.error"
    message = "An agent error occurred."

    def __init__(self, **context: Any) -> None:
        super().__init__(**context)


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


class AgentApprovalPending(AgentError):
    code = "agent.approval_pending"
    message = "Agent run is awaiting approval."


class AgentCancelled(AgentError):
    code = "agent.cancelled"
    message = "Agent run cancelled."


class AgentFailed(AgentError):
    code = "agent.failed"
    message = "Agent run failed."


class AgentCompleted(AgentError):
    code = "agent.completed"
    message = "Agent run completed."


class DelegationNotAllowed(AgentError):
    code = "agent.delegation_not_allowed"
    message = "This agent run is not allowed to delegate."


class DelegationScopeError(AgentError):
    code = "agent.delegation_scope"
    message = "Delegated scope exceeds the parent agent's permissions."


class DelegationLimitExceeded(AgentError):
    code = "agent.delegation_limit"
    message = "Delegation depth or fan-out limit exceeded."


class ToolNotInDelegationScope(AgentError):
    code = "agent.tool_not_in_delegation_scope"
    message = "Tool is outside this delegated run's scope."


class AgentProviderNotConfigured(AgentError):
    code = "agent.provider_not_configured"
    message = "No real AI provider is configured for agent runs."


class AgentToolNotAllowed(AgentError):
    code = "agent.tool_not_allowed"
    message = "Tool is not in this agent's allowed_tools whitelist."


class MemoryPortMissing(AgentError):
    code = "agent.memory_port_missing"
    message = "Memory port not configured."


class SandboxError(DomainError):
    code = "sandbox.error"
    message = "A sandbox error occurred."


class SandboxTimeout(SandboxError):
    code = "sandbox.timeout"
    message = "Sandbox execution timed out."


class SandboxCancelled(SandboxError):
    code = "sandbox.cancelled"
    message = "Sandbox execution cancelled."


class SandboxNotRunning(SandboxError):
    code = "sandbox.not_running"
    message = "Sandbox session is not running."
