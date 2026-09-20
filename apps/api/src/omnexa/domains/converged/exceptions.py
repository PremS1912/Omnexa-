"""Exceptions for Converged Intelligence Layer (Phase 36)."""

from typing import Any

from omnexa.core.exceptions import DomainError


class ConvergedIntelligenceError(DomainError):
    """Base exception for converged intelligence domain."""

    code: str = 'converged.error'
    message: str = 'A converged intelligence error occurred.'


class RecommendationNotFound(ConvergedIntelligenceError):
    """Raised when a strategic recommendation is not found."""

    code: str = 'converged.recommendation_not_found'
    message: str = 'Recommendation was not found.'

    def __init__(self, recommendation_id: Any) -> None:
        super().__init__(recommendation_id=str(recommendation_id))


class RecommendationAlreadyDecided(ConvergedIntelligenceError):
    """Raised when deciding on an already decided recommendation."""

    code: str = 'converged.recommendation_already_decided'
    message: str = 'Recommendation is already decided.'

    def __init__(self, recommendation_id: Any, status: str) -> None:
        super().__init__(recommendation_id=str(recommendation_id), status=status)


class RunNotFound(ConvergedIntelligenceError):
    """Raised when a converged intelligence run is not found."""

    code: str = 'converged.run_not_found'
    message: str = 'Converged run was not found.'

    def __init__(self, run_id: Any) -> None:
        super().__init__(run_id=str(run_id))

