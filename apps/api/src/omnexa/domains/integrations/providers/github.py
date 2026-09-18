"""GitHub proof-provider adapter."""

from typing import Any, cast
from urllib.parse import urlencode

import httpx

from omnexa.core.config import settings
from omnexa.domains.integrations.credentials import redact
from omnexa.domains.integrations.exceptions import (
    ProviderAuthenticationError,
    ProviderError,
    ProviderRateLimited,
)
from omnexa.domains.integrations.executor import SafeHttpClient
from omnexa.domains.integrations.registry import ProviderAdapter


class GitHubAdapter(ProviderAdapter):
    key = 'github'
    api_host = 'api.github.com'

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self.client = client
        self.http = SafeHttpClient(
            {self.api_host, 'github.com'},
            client=client,
        )

    def authorization_url(self, state: str, redirect_uri: str) -> str:
        client_id = settings.github_client_id
        if not client_id:
            raise ProviderAuthenticationError(message='GitHub OAuth client is not configured')
        query = urlencode(
            {
                'client_id': client_id,
                'redirect_uri': redirect_uri,
                'scope': 'repo read:user',
                'state': state,
            }
        )
        return f'https://github.com/login/oauth/authorize?{query}'

    async def exchange_code(self, code: str, redirect_uri: str) -> dict[str, Any]:
        client_id = settings.github_client_id
        client_secret = settings.github_client_secret
        if not client_id or not client_secret:
            raise ProviderAuthenticationError(message='GitHub OAuth client is not configured')
        response = await self.http.request(
            'POST',
            'https://github.com/login/oauth/access_token',
            headers={'Accept': 'application/json'},
            data={
                'client_id': client_id,
                'client_secret': client_secret,
                'code': code,
                'redirect_uri': redirect_uri,
            },
        )
        if response.status_code == 429:
            raise ProviderRateLimited()
        if response.status_code >= 400:
            raise ProviderAuthenticationError()
        try:
            payload = response.json()
        except ValueError as exc:
            raise ProviderAuthenticationError() from exc
        if not payload.get('access_token'):
            raise ProviderAuthenticationError()
        payload['scope'] = str(payload.get('scope', 'repo read:user')).split()
        return cast(dict[str, Any], payload)

    async def refresh(self, credentials: dict[str, Any]) -> dict[str, Any]:
        return credentials

    async def execute(
        self,
        connection_id: str,
        action_key: str,
        arguments: dict[str, Any],
        credentials: dict[str, Any],
    ) -> dict[str, Any]:
        token = credentials.get('access_token')
        if not token:
            raise ProviderAuthenticationError()
        headers = {
            'Accept': 'application/vnd.github+json',
            'Authorization': f'Bearer {token}',
            'X-GitHub-Api-Version': '2022-11-28',
        }
        if action_key == 'github.repository.read':
            owner = arguments['owner']
            repo = arguments['repo']
            response = await self.http.request(
                'GET', f'https://api.github.com/repos/{owner}/{repo}', headers=headers
            )
        elif action_key == 'github.issue.read':
            owner = arguments['owner']
            repo = arguments['repo']
            number = arguments['number']
            response = await self.http.request(
                'GET',
                f'https://api.github.com/repos/{owner}/{repo}/issues/{number}',
                headers=headers,
            )
        elif action_key == 'github.pull_request.read':
            owner = arguments['owner']
            repo = arguments['repo']
            number = arguments['number']
            response = await self.http.request(
                'GET',
                f'https://api.github.com/repos/{owner}/{repo}/pulls/{number}',
                headers=headers,
            )
        elif action_key == 'github.issue_comment.write':
            owner = arguments['owner']
            repo = arguments['repo']
            number = arguments['number']
            response = await self.http.request(
                'POST',
                f'https://api.github.com/repos/{owner}/{repo}/issues/{number}/comments',
                headers=headers,
                json={'body': arguments['body']},
            )
        else:
            raise ProviderError(message='GitHub action is not implemented')
        if response.status_code == 401:
            raise ProviderAuthenticationError()
        if response.status_code == 429:
            raise ProviderRateLimited()
        if response.status_code >= 400:
            raise ProviderError(message='GitHub request failed')
        try:
            payload = response.json()
        except ValueError as exc:
            raise ProviderError(message='GitHub returned an invalid response') from exc
        return cast(dict[str, Any], redact(payload))

    def verify_webhook(
        self,
        raw_body: bytes,
        headers: dict[str, str],
        credentials: dict[str, Any],
    ) -> tuple[str, dict[str, Any]]:
        import hashlib
        import hmac

        signature = headers.get('x-hub-signature-256', '')
        secret = credentials.get('webhook_secret')
        if not secret or not signature.startswith('sha256='):
            raise ProviderError(message='GitHub webhook secret is unavailable')
        expected = 'sha256=' + hmac.new(str(secret).encode(), raw_body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, signature):
            raise ProviderError(message='GitHub webhook signature is invalid')
        try:
            payload = __import__('json').loads(raw_body.decode())
        except (UnicodeDecodeError, ValueError) as exc:
            raise ProviderError(message='GitHub webhook body is malformed') from exc
        event_id = headers.get('x-github-delivery') or payload.get('guid')
        if not event_id:
            raise ProviderError(message='GitHub webhook event id is missing')
        return str(event_id), {'type': headers.get('x-github-event', 'unknown'), 'payload': payload}
