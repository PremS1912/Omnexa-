"""Jobs domain exceptions."""

from omnexa.core.exceptions import DomainError


class JobNotFound(DomainError):
    code = 'job.not_found'
    message = 'Job not found.'


class JobAlreadyExists(DomainError):
    code = 'job.already_exists'
    message = 'A job with this idempotency key already exists.'


class JobInvalidState(DomainError):
    code = 'job.invalid_state'
    message = 'Job is in an invalid state for this operation.'
