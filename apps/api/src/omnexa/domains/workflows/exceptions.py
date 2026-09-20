"""Workflow automation domain exceptions (Phase 24)."""


class WorkflowError(Exception):
    """Base exception for workflow domain errors."""

    code: str = 'workflow.error'
    message: str = 'A workflow error occurred'

    def __init__(self, message: str | None = None, code: str | None = None) -> None:
        if message:
            self.message = message
        if code:
            self.code = code
        super().__init__(self.message)


class WorkflowDefinitionNotFound(WorkflowError):
    """Workflow definition was not found."""

    code = 'workflow.definition_not_found'
    message = 'Workflow definition not found'


class WorkflowDefinitionAlreadyExists(WorkflowError):
    """Workflow definition with name already exists in organisation."""

    code = 'workflow.definition_already_exists'
    message = 'Workflow definition with this name already exists'


class WorkflowRunNotFound(WorkflowError):
    """Workflow run was not found."""

    code = 'workflow.run_not_found'
    message = 'Workflow run not found'


class WorkflowApprovalNotFound(WorkflowError):
    """Workflow approval request was not found."""

    code = 'workflow.approval_not_found'
    message = 'Workflow approval request not found'


class WorkflowApprovalAlreadyDecided(WorkflowError):
    """Workflow approval request has already been decided."""

    code = 'workflow.approval_already_decided'
    message = 'Workflow approval request has already been decided'


class WorkflowInvalidState(WorkflowError):
    """Workflow is in an invalid state for the requested action."""

    code = 'workflow.invalid_state'
    message = 'Workflow is in an invalid state for this operation'


class WorkflowExecutionError(WorkflowError):
    """An error occurred during workflow step execution."""

    code = 'workflow.execution_failed'
    message = 'Workflow execution step failed'


class WorkflowValidationError(WorkflowError):
    """Workflow validation error."""

    code = 'workflow.validation_failed'
    message = 'Workflow validation failed'


class WorkflowNotEnabledError(WorkflowError):
    """Workflow is not enabled."""

    code = 'workflow.not_enabled'
    message = 'Workflow is disabled'


class WorkflowInvalidStepError(WorkflowError):
    """Workflow step configuration is invalid."""

    code = 'workflow.invalid_step'
    message = 'Workflow step is invalid'


class WorkflowStepConditionFailedError(WorkflowError):
    """Workflow step condition was not met."""

    code = 'workflow.condition_failed'
    message = 'Workflow step condition evaluated to false'


# Aliases for convenience
WorkflowNotFoundError = WorkflowDefinitionNotFound
WorkflowAlreadyExistsError = WorkflowDefinitionAlreadyExists
WorkflowRunNotFoundError = WorkflowRunNotFound
WorkflowApprovalNotFoundError = WorkflowApprovalNotFound
WorkflowApprovalAlreadyDecidedError = WorkflowApprovalAlreadyDecided
