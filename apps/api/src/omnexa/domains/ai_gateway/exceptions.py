"""AI Gateway exceptions."""

from typing import Any

from omnexa.core.exceptions import DomainError


class GatewayError(DomainError):
    code = 'gateway.error'
    message = 'A gateway error occurred.'

    def __init__(self, **context: Any) -> None:
        super().__init__(**context)


class ProviderTimeout(GatewayError):
    code = 'gateway.provider_timeout'
    message = 'Provider request timed out.'


class ProviderRateLimited(GatewayError):
    code = 'gateway.provider_rate_limited'
    message = 'Provider rate limited.'


class ProviderContentFiltered(GatewayError):
    code = 'gateway.provider_content_filtered'
    message = 'Provider filtered content.'


class ProviderAuthError(GatewayError):
    code = 'gateway.provider_auth_error'
    message = 'Provider authentication failed.'


class ProviderBusy(GatewayError):
    code = 'gateway.provider_busy'
    message = 'Provider is busy.'


class GatewayNotImplemented(GatewayError):
    code = 'gateway.provider_not_implemented'
    message = 'Provider adapter not implemented.'


class GatewayRetryExhausted(GatewayError):
    code = 'gateway.retry_exhausted'
    message = 'All retry attempts exhausted.'
