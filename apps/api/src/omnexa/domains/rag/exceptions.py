"""RAG domain exceptions (Phase 8).

Every failure is explicit and typed: an unconfigured embedding provider
or an unextractable document is never reported as indexed/retrieved.
"""

from typing import Any

from omnexa.core.exceptions import DomainError


class RagError(DomainError):
    code = "rag.error"
    message = "A RAG error occurred."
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


class RagValidationFailed(RagError):
    code = "rag.validation_failed"
    message = "RAG validation failed."
    status_code = 422


class EmbeddingNotConfigured(RagError):
    code = "rag.embedding_not_configured"
    message = "Embedding provider is not configured."
    status_code = 503


class EmbeddingUnavailable(RagError):
    code = "rag.embedding_unavailable"
    message = "Embedding provider failed to produce embeddings."
    status_code = 502
