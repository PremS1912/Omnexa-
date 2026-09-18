"""Slack proof-provider adapter."""

import hashlib
import hmac
import json
import time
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


class SlackAdapter(ProviderAdapter):
    key = 'slack'
    api_host = 'slack.com'

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self.client = client
        self.http = SafeHttpClient(
            {self.api_host},
            client=client,
        )

    def authorization_url(self, state: str, redirect_uri: str) -> str:
        client_id = settings.slack_client_id
        if not client_id:
            raise ProviderAuthenticationError(message='Slack OAuth client is not configured')
        query = urlencode(
            {
                'client_id': client_id,
                'redirect_uri': redirect_uri,
                'scope': 'channels:read groups:read mpim:read im:read chat:write',
                'state': state,
            }
        )
        return f'https://slack.com/oauth/v2/authorize?{query}'

    async def exchange_code(self, code: str, redirect_uri: str) -> dict[str, Any]:
        client_id = settings.slack_client_id
        client_secret = settings.slack_client_secret
        if not client_id or not client_secret:
            raise ProviderAuthenticationError(message='Slack OAuth client is not configured')
        response = await self.http.request(
            'POST',
            'https://slack.com/api/oauth.v2.access',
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
        if not payload.get('ok') or not payload.get('access_token'):
            raise ProviderAuthenticationError()
        payload['scope'] = str(payload.get('scope', '')).split()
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
        headers = {'Authorization': f'Bearer {token}'}
        if action_key == 'slack.channels.read':
            response = await self.http.request(
                'GET', 'https://slack.com/api/conversations.list', headers=headers
            )
        elif action_key == 'slack.messages.read':
            channel = arguments['channel']
            response = await self.http.request(
                'GET',
                'https://slack.com/api/conversations.history',
                headers=headers,
                params={'channel': channel, 'limit': min(int(arguments.get('limit', 20)), 100)},
            )
        elif action_key == 'slack.messages.write':
            response = await self.http.request(
                'POST',
                'https://slack.com/api/chat.postMessage',
                headers=headers,
                json={'channel': arguments['channel'], 'text': arguments['text']},
            )
        else:
            raise ProviderError(message='Slack action is not implemented')
        if response.status_code == 401:
            raise ProviderAuthenticationError()
        if response.status_code == 429:
            raise ProviderRateLimited()
        if response.status_code >= 400:
            raise ProviderError(message='Slack request failed')
        try:
            payload = response.json()
        except ValueError as exc:
            raise ProviderError(message='Slack returned an invalid response') from exc
        if not payload.get('ok'):
            raise ProviderError(message='Slack request was rejected')
        return cast(dict[str, Any], redact(payload))

    def verify_webhook(
        self,
        raw_body: bytes,
        headers: dict[str, str],
        credentials: dict[str, Any],
    ) -> tuple[str, dict[str, Any]]:
        secret = credentials.get('signing_secret')
        timestamp = headers.get('x-slack-request-timestamp', '')
        signature = headers.get('x-slack-signature', '')
        if not secret or not timestamp or not signature:
            raise ProviderError(message='Slack webhook secret is unavailable')
        try:
            timestamp_value = int(timestamp)
        except ValueError as exc:
            raise ProviderError(message='Slack webhook timestamp is invalid') from exc
        if abs(time.time() - timestamp_value) > 300:
            raise ProviderError(message='Slack webhook timestamp is outside the replay window')
        base = f'v0:{timestamp}:'.encode() + raw_body
        expected = 'v0=' + hmac.new(str(secret).encode(), base, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, signature):
            raise ProviderError(message='Slack webhook signature is invalid')
        try:
            payload = json.loads(raw_body.decode())
        except (UnicodeDecodeError, ValueError) as exc:
            raise ProviderError(message='Slack webhook body is malformed') from exc
        event_id = payload.get('event_id') or payload.get('challenge')
        if not event_id:
            raise ProviderError(message='Slack webhook event id is missing')
        return str(event_id), {'type': payload.get('type', 'unknown'), 'payload': payload}
