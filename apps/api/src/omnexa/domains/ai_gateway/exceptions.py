"""AI Gateway exceptions."""

from typing import Any

from omnexa.core.exceptions import DomainError


class GatewayError(DomainError):
    code = "gateway.error"
    message = "A gateway error occurred."

    def __init__(self, message: str | None = None, **context: Any) -> None:
        if message:
            self.message = message
        elif "detail" in context and context["detail"]:
            self.message = str(context["detail"])
        self.provider = context.get("provider", "")
        super().__init__(**context)


class ProviderTimeout(GatewayError):
    code = "gateway.provider_timeout"
    message = "Provider request timed out."


class ProviderRateLimited(GatewayError):
    code = "gateway.provider_rate_limited"
    message = "Provider rate limited."


class ProviderContentFiltered(GatewayError):
    code = "gateway.provider_content_filtered"
    message = "Provider filtered content."


class ProviderAuthError(GatewayError):
    code = "gateway.provider_auth_error"
    message = "Provider authentication failed."


class ProviderBusy(GatewayError):
    code = "gateway.provider_busy"
    message = "Provider is busy."


class GatewayNotImplemented(GatewayError):
    code = "gateway.provider_not_implemented"
    message = "Provider adapter not implemented."


class GatewayRetryExhausted(GatewayError):
    code = "gateway.retry_exhausted"
    message = "All retry attempts exhausted."


class ProviderNotConfigured(GatewayError):
    """No real AI provider is configured for this environment.

    Raised instead of silently answering from a test/fake adapter,
    notably in production when AI_PROVIDER/AI_BASE_URL/AI_API_KEY are
    unset. Maps to HTTP 503: the deployment, not the request, is wrong.
    """

    code = "gateway.provider_not_configured"
    message = (
        "No AI provider is configured. Set AI_PROVIDER (and AI_BASE_URL / "
        "AI_API_KEY as required) to a real provider."
    )


class ProviderUnavailable(GatewayError):
    code = "gateway.provider_unavailable"
    message = "Provider runtime is unavailable or unreachable."


class ProviderBadRequest(GatewayError):
    code = "gateway.provider_bad_request"
    message = "Provider rejected the request as invalid."


class ProviderContextOverflow(GatewayError):
    code = "gateway.provider_context_overflow"
    message = "Input context exceeds model context window limit."


class ProviderUnsupported(GatewayError):
    code = "gateway.provider_unsupported"
    message = "Requested capability is not supported by provider/model."


class ProviderUnknown(GatewayError):
    code = "gateway.provider_unknown"
    message = "An unclassified provider error occurred."
