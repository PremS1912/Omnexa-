"""Model domain exceptions."""

from typing import Any

from omnexa.core.exceptions import DomainError


class ModelError(DomainError):
    code = 'models.error'
    message = 'A model error occurred.'

    def __init__(self, **context: Any) -> None:
        super().__init__(**context)


class ProviderNotFound(ModelError):
    code = 'models.provider_not_found'
    message = 'Provider not found.'


class ModelNotFound(ModelError):
    code = 'models.model_not_found'
    message = 'Model not found.'


class ProviderAlreadyExists(ModelError):
    code = 'models.provider_already_exists'
    message = 'Provider already exists.'


class ModelAlreadyExists(ModelError):
    code = 'models.model_already_exists'
    message = 'Model already exists.'


class ModelDisabled(ModelError):
    code = 'models.model_disabled'
    message = 'Model is disabled.'


class ModelNotRegistered(ModelError):
    code = 'models.model_not_registered'
    message = 'Model is not registered.'
