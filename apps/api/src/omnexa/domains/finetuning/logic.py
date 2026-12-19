"""Pure fine-tuning logic (Phase 27): consent, validation, splits, scoring.

No I/O and no model calls — everything here is deterministic so it can be
unit-tested without a database, network or GPU.
"""

import hashlib
import json
import re
from typing import Any

from omnexa.domains.finetuning.exceptions import ConsentRequired, FineTuningValidationFailed

SOURCE_TYPES = ("synthetic", "manual", "licensed", "production", "memory")
# Sources that are never training data without an explicit, separate,
# approved decision (local-ai-and-hardware.md section 8, memory.md section 9).
SEPARATE_CONSENT_SOURCE_TYPES = ("production", "memory")
SCORING_TYPES = ("exact", "contains", "regex")
MAX_EXAMPLE_CHARS = 20000
MAX_MESSAGES_PER_EXAMPLE = 50

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("bearer_token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{16,}")),
    (
        "api_key_assignment",
        re.compile(r"(?i)\b(?:api[_-]?key|secret|password|token)\s*[:=]\s*\S{8,}"),
    ),
    ("sk_token", re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
)
_PII_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("email_address", re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")),
    (
        "phone_number",
        re.compile(
            r"(?<!\d)(?:\+?\d{1,3}[\s\-]?)?(?:\d{5}[\s\-]?\d{5}|\d{3}[\s\-]\d{3}[\s\-]\d{4})(?!\d)"
        ),
    ),
    ("credit_card_like", re.compile(r"(?<!\d)(?:\d[ \-]?){15}\d(?!\d)")),
)


def validate_consent(
    source_type: str,
    consent_approved: bool,
    consent_reference: str | None,
    separate_consent_approved: bool,
) -> None:
    """Reject datasets without consent provenance; production/memory need more."""
    if source_type not in SOURCE_TYPES:
        raise FineTuningValidationFailed(
            message=f"source_type must be one of {', '.join(SOURCE_TYPES)}."
        )
    if not consent_approved or not (consent_reference or "").strip():
        raise ConsentRequired(
            message="Dataset requires consent_approved=true and a consent_reference."
        )
    if source_type in SEPARATE_CONSENT_SOURCE_TYPES and not separate_consent_approved:
        raise ConsentRequired(
            message=(
                f"{source_type} data is never training data without an explicit, "
                "separate, approved decision (separate_consent_approved=true)."
            )
        )


def _scan_text(text: str) -> list[str]:
    """Reject secret-looking content; return PII-pattern warnings."""
    for name, pattern in _SECRET_PATTERNS:
        if pattern.search(text):
            raise FineTuningValidationFailed(
                message=f"Example rejected: contains a possible secret ({name})."
            )
    return [f"possible_pii:{name}" for name, pattern in _PII_PATTERNS if pattern.search(text)]


def normalize_example(
    instruction: str | None,
    response: str | None,
    messages: list[dict[str, str]] | None,
) -> tuple[dict[str, Any], list[str]]:
    """Validate one example and return its canonical payload plus warnings."""
    if messages:
        if instruction or response:
            raise FineTuningValidationFailed(
                message="Provide either messages or instruction/response, not both."
            )
        if len(messages) > MAX_MESSAGES_PER_EXAMPLE:
            raise FineTuningValidationFailed(message="Too many messages in one example.")
        cleaned: list[dict[str, str]] = []
        warnings: list[str] = []
        for message in messages:
            role = str(message.get("role", "")).strip()
            content = str(message.get("content", "")).strip()
            if role not in ("system", "user", "assistant") or not content:
                raise FineTuningValidationFailed(
                    message="Each message needs role system/user/assistant and non-empty content."
                )
            if len(content) > MAX_EXAMPLE_CHARS:
                raise FineTuningValidationFailed(message="Example exceeds maximum size.")
            warnings.extend(_scan_text(content))
            cleaned.append({"role": role, "content": content})
        if not any(m["role"] == "assistant" for m in cleaned):
            raise FineTuningValidationFailed(
                message="Messages example needs at least one assistant message."
            )
        return {"messages": cleaned}, sorted(set(warnings))
    instruction_text = (instruction or "").strip()
    response_text = (response or "").strip()
    if not instruction_text or not response_text:
        raise FineTuningValidationFailed(
            message="Example needs non-empty instruction and response, or messages."
        )
    if len(instruction_text) > MAX_EXAMPLE_CHARS or len(response_text) > MAX_EXAMPLE_CHARS:
        raise FineTuningValidationFailed(message="Example exceeds maximum size.")
    warnings = _scan_text(instruction_text) + _scan_text(response_text)
    return (
        {"instruction": instruction_text, "response": response_text},
        sorted(set(warnings)),
    )


def content_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def assign_splits(hashes: list[str], validation_ratio: float) -> dict[str, str]:
    """Deterministic train/validation split keyed by content hash order."""
    ordered = sorted(hashes)
    count = len(ordered)
    if count == 0 or validation_ratio <= 0:
        validation_count = 0
    elif count == 1:
        validation_count = 0
    else:
        validation_count = min(count - 1, max(1, round(count * validation_ratio)))
    validation = set(ordered[:validation_count])
    return {h: ("validation" if h in validation else "train") for h in ordered}


def validate_scoring(scoring_type: str, expected: str) -> None:
    if scoring_type not in SCORING_TYPES:
        raise FineTuningValidationFailed(
            message=f"scoring_type must be one of {', '.join(SCORING_TYPES)}."
        )
    if not expected.strip():
        raise FineTuningValidationFailed(message="Eval case expected value must not be empty.")
    if scoring_type == "regex":
        try:
            re.compile(expected)
        except re.error as exc:
            raise FineTuningValidationFailed(message=f"Invalid regex in eval case: {exc}") from exc


def score_output(scoring_type: str, expected: str, output: str | None) -> bool:
    """Deterministic scoring of a supplied candidate output. No model call."""
    if output is None:
        return False
    if scoring_type == "exact":
        return output.strip() == expected.strip()
    if scoring_type == "contains":
        return expected in output
    if scoring_type == "regex":
        return re.search(expected, output) is not None
    raise FineTuningValidationFailed(message=f"Unknown scoring_type: {scoring_type}")


def comparison_verdict(baseline_pass_rate: float, candidate_pass_rate: float) -> str:
    if candidate_pass_rate > baseline_pass_rate:
        return "win"
    if candidate_pass_rate < baseline_pass_rate:
        return "loss"
    return "tie"
