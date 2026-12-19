"""Fine-tuning domain exceptions (Phase 27).

Every gate failure is explicit and typed: missing consent, a promotion
without an eval win, or unavailable training hardware is never reported
as success (ADR-0023).
"""

from typing import Any

from omnexa.core.exceptions import DomainError


class FineTuningError(DomainError):
    code = "finetuning.error"
    message = "A fine-tuning error occurred."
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


class FineTuningNotFound(FineTuningError):
    code = "finetuning.not_found"
    message = "Fine-tuning resource not found."
    status_code = 404


class FineTuningValidationFailed(FineTuningError):
    code = "finetuning.validation_failed"
    message = "Fine-tuning validation failed."
    status_code = 422


class ConsentRequired(FineTuningError):
    code = "finetuning.consent_required"
    message = "Training data requires explicit consent provenance."
    status_code = 422


class DuplicateExample(FineTuningError):
    code = "finetuning.duplicate_example"
    message = "An identical example already exists in this dataset."
    status_code = 409


class InvalidStateTransition(FineTuningError):
    code = "finetuning.invalid_state_transition"
    message = "This state transition is not allowed."
    status_code = 409


class PromotionGateFailed(FineTuningError):
    code = "finetuning.promotion_gate_failed"
    message = "Adapter promotion requires a passing eval comparison and explicit approval."
    status_code = 409
