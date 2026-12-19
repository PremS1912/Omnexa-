"""Model Routing domain exceptions (Phase 25)."""

from typing import Any

from omnexa.core.exceptions import DomainError


class RoutingError(DomainError):
    """Base exception for model routing errors."""

    code = "routing.error"
    message = "A model routing error occurred."

    def __init__(self, message: str | None = None, **context: Any) -> None:
        if message:
            self.message = message
        super().__init__(**context)


class RoutingPolicyNotFound(RoutingError):
    """Routing policy was not found."""

    code = "routing.policy_not_found"
    message = "Routing policy not found."


class RoutingPolicyAlreadyExists(RoutingError):
    """Routing policy with name already exists for this organization."""

    code = "routing.policy_already_exists"
    message = "Routing policy with this name already exists."


class RoutingRuleNotFound(RoutingError):
    """Routing rule was not found."""

    code = "routing.rule_not_found"
    message = "Routing rule not found."


class PrivacyViolationError(RoutingError):
    """Raised when privacy constraint prohibits routing to an external/cloud provider."""

    code = "routing.privacy_violation"
    message = "Privacy constraint violated: request cannot be routed to a cloud provider."


class NoEligibleModelError(RoutingError):
    """No active model satisfies the routing constraints and capabilities."""

    code = "routing.no_eligible_model"
    message = "No model eligible for the specified routing criteria."


class RoutingNotConfigured(RoutingError):
    """No default model is configured for production routing.

    Raised instead of silently routing to the development
    "test-model" default. Maps to HTTP 503.
    """

    code = "routing.not_configured"
    message = (
        "No AI provider/model is configured. Set AI_PROVIDER and "
        "AI_MODEL, or create a routing policy rule for this role."
    )
