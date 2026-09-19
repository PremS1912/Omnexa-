"""Integration domain exceptions."""

from typing import Any

from omnexa.core.exceptions import DomainError


class IntegrationError(DomainError):
    code = 'integration.error'
    message = 'An integration error occurred.'
    status_code = 500

    def __init__(self, **context: Any) -> None:
        self.message = str(context.get('message', self.message))
        if 'code' in context:
            self.code = str(context['code'])
        if 'status_code' in context:
            self.status_code = int(context['status_code'])
        super().__init__(**context)

    def as_problem(self, request: Any = None) -> dict[str, Any]:
        problem: dict[str, Any] = {
            'type': f'https://omnexa.invalid/problems/{self.code.replace(".", "-")}',
            'title': self.message,
            'status': self.status_code,
            'code': self.code,
            'detail': self.message,
        }
        if request is not None:
            request_id = getattr(request, 'headers', {}).get('x-request-id')
            if request_id:
                problem['request_id'] = request_id
            url = getattr(request, 'url', None)
            if url is not None:
                problem['instance'] = getattr(url, 'path', str(url))
        errors = self.context.get('errors')
        if isinstance(errors, list):
            problem['errors'] = errors
        return problem


class IntegrationNotFound(IntegrationError):
    code = 'integration.not_found'
    message = 'Integration not found.'
    status_code = 404


class OAuthRedirectUriInvalid(IntegrationError):
    code = 'integration.oauth_redirect_uri_invalid'
    message = 'OAuth redirect URI is not allowed.'
    status_code = 400


class ConnectionNotFound(IntegrationError):
    code = 'integration.connection_not_found'
    message = 'Integration connection not found.'
    status_code = 404


class ConnectionInactive(IntegrationError):
    code = 'integration.connection_inactive'
    message = 'Integration connection is not active.'
    status_code = 409


class ProviderNotRegistered(IntegrationError):
    code = 'integration.provider_not_registered'
    message = 'Integration provider is not registered.'
    status_code = 404


class ActionNotRegistered(IntegrationError):
    code = 'integration.action_not_registered'
    message = 'Integration action is not registered.'
    status_code = 404


class ActionValidationFailed(IntegrationError):
    code = 'integration.action_validation_failed'
    message = 'Integration action validation failed.'
    status_code = 422


class ApprovalRequired(IntegrationError):
    code = 'integration.approval_required'
    message = 'Approval is required for this integration action.'
    status_code = 428


class ApprovalNotFound(IntegrationError):
    code = 'integration.approval_not_found'
    message = 'Integration approval not found.'
    status_code = 404


class ApprovalExpired(IntegrationError):
    code = 'integration.approval_expired'
    message = 'Integration approval has expired.'
    status_code = 410


class ProviderError(IntegrationError):
    code = 'integration.provider_error'
    message = 'Integration provider request failed.'
    status_code = 502


class ProviderAuthenticationError(ProviderError):
    code = 'integration.provider_authentication_error'
    message = 'Integration provider authentication failed.'
    status_code = 401


class ProviderRateLimited(ProviderError):
    code = 'integration.provider_rate_limited'
    message = 'Integration provider rate limit exceeded.'
    status_code = 429


class ProviderTimeout(ProviderError):
    code = 'integration.provider_timeout'
    message = 'Integration provider request timed out.'
    status_code = 504


class ProviderPayloadTooLarge(ProviderError):
    code = 'integration.provider_payload_too_large'
    message = 'Integration provider payload exceeds the configured limit.'
    status_code = 413


class CircuitOpen(IntegrationError):
    code = 'integration.circuit_open'
    message = 'Integration circuit is open.'
    status_code = 503


class WebhookError(IntegrationError):
    code = 'integration.webhook_error'
    message = 'Webhook verification failed.'
    status_code = 400


class WebhookSignatureInvalid(WebhookError):
    code = 'integration.webhook_signature_invalid'
    message = 'Webhook signature is invalid.'
    status_code = 401


class WebhookReplayDetected(WebhookError):
    code = 'integration.webhook_replay_detected'
    message = 'Webhook event was replayed or expired.'
    status_code = 400


class WebhookDuplicate(WebhookError):
    code = 'integration.webhook_duplicate'
    message = 'Webhook event has already been processed.'
    status_code = 409


class WebhookEventNotFound(WebhookError):
    code = 'integration.webhook_event_not_found'
    message = 'Webhook event not found.'
    status_code = 404


class CredentialError(IntegrationError):
    code = 'integration.credential_error'
    message = 'Integration credentials are unavailable.'
    status_code = 400


class IdempotencyConflict(IntegrationError):
    code = 'integration.idempotency_conflict'
    message = 'Idempotency key was already used for different action arguments.'
    status_code = 409
