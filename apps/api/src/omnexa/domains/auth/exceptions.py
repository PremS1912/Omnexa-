"""Auth domain exceptions."""

from typing import Any

from omnexa.core.exceptions import DomainError


class AuthError(DomainError):
    code = "auth.error"
    message = "Authentication required."

    def __init__(self, **context: Any) -> None:
        super().__init__(**context)


class InvalidCredentials(AuthError):
    code = "auth.invalid_credentials"
    message = "Invalid credentials."


class TokenExpired(AuthError):
    code = "auth.token_expired"
    message = "Access token has expired."


class TokenRevoked(AuthError):
    code = "auth.token_revoked"
    message = "Session has been revoked."


class TokenInvalid(AuthError):
    code = "auth.token_invalid"
    message = "Invalid token."


class InsufficientPermission(DomainError):
    code = "auth.insufficient_permission"
    message = "Insufficient permission."


class OrganizationNotFound(DomainError):
    code = "auth.organization_not_found"
    message = "Organization not found."


class OrganizationSlugTaken(DomainError):
    code = "auth.organization_slug_taken"
    message = "An organization with this slug already exists."


class UserAlreadyExists(DomainError):
    code = "auth.user_already_exists"
    message = "An account with this email already exists."


class EmailNotVerified(DomainError):
    code = "auth.email_not_verified"
    message = "Email address is not verified."


class PasswordResetTokenInvalid(AuthError):
    code = "auth.password_reset_token_invalid"
    message = "This reset link is invalid or has expired. Request a new one."
