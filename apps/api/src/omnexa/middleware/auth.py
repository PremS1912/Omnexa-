"""Auth middleware — access token validation."""

from typing import Any

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from omnexa.core.logging import get_logger

logger = get_logger('auth.middleware')


class AuthMiddleware(BaseHTTPMiddleware):
    """Validate access tokens and set request state."""

    async def dispatch(self, request: Request, call_next: Any) -> Any:
        auth_header = request.headers.get('Authorization', '')
        user_id = None
        organization_id = None

        if auth_header.startswith('Bearer '):
            token = auth_header[7:]
            try:
                from omnexa.domains.auth.service import decode_access_token

                payload = decode_access_token(token)
                user_id = payload['sub']
                organization_id = payload['org']
            except Exception:
                logger.info('auth.invalid_token', path=request.url.path)

        request.state.user_id = user_id
        request.state.organization_id = organization_id

        response = await call_next(request)
        return response
