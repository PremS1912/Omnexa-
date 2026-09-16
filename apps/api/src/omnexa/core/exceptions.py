"""Core exceptions."""

from typing import Any


class DomainError(Exception):
    """Base class for domain errors."""

    code: str = 'domain.error'
    message: str = 'A domain error occurred.'

    def __init__(self, **context: Any) -> None:
        self.context = context
        super().__init__(self.message)
