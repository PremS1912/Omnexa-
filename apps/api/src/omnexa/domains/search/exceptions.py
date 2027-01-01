"""Web search exceptions (Phase 11)."""

from typing import Any

from omnexa.core.exceptions import DomainError


class SearchError(DomainError):
    code = "search.error"
    message = "A web search error occurred."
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


class SearchNotConfigured(SearchError):
    """No usable provider: search is disabled rather than faked."""

    code = "search.not_configured"
    message = (
        "Web search is not configured (SEARCH_PROVIDER=disabled, or an "
        "unknown provider; unset it for the DuckDuckGo fallback or set "
        "SEARCH_API_KEY for Brave)."
    )
    status_code = 503


class SearchProviderError(SearchError):
    """The upstream provider failed or returned an unusable payload.

    Upstream bodies are never echoed (they may contain request details);
    only the status class is reported.
    """

    code = "search.provider_error"
    message = "The web search provider failed to return results."
    status_code = 502


class SearchTimeout(SearchError):
    code = "search.timeout"
    message = "The web search provider timed out."
    status_code = 504


class SearchValidationFailed(SearchError):
    code = "search.validation_failed"
    message = "Web search request validation failed."
    status_code = 422
