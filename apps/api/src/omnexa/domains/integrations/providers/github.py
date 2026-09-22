"""GitHub proof-provider adapter."""

import hashlib
import hmac
import json
from typing import Any, cast
from urllib.parse import urlencode
from uuid import UUID

import httpx

from omnexa.core.config import settings
from omnexa.domains.integrations.credentials import redact
from omnexa.domains.integrations.exceptions import (
    ProviderAuthenticationError,
    ProviderError,
    ProviderRateLimited,
)
from omnexa.domains.integrations.executor import SafeHttpClient, generate_pkce_pair
from omnexa.domains.integrations.registry import ProviderAdapter


def _parse_scopes(value: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(scope for scope in value.replace(",", " ").split() if scope))


def _requested_scopes() -> tuple[str, ...]:
    scopes = _parse_scopes(settings.github_scopes)
    if not scopes:
        raise ProviderAuthenticationError(message="GitHub OAuth scopes are not configured")
    return scopes


class GitHubAdapter(ProviderAdapter):
    key = "github"
    api_host = "api.github.com"
    auth_host = "github.com"
    redirect_allowlist = frozenset({"github.com", "githubusercontent.com"})

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self.client = client
        self.http = SafeHttpClient(
            {self.api_host, self.auth_host},
            client=client,
            integration_key="github",
        )

    def authorization_url(
        self,
        state: str,
        redirect_uri: str,
        *,
        pkce: bool = False,
        code_challenge: str | None = None,
    ) -> str:
        client_id = settings.github_client_id
        if not client_id:
            raise ProviderAuthenticationError(message="GitHub OAuth client is not configured")
        requested_scopes = _requested_scopes()
        params: dict[str, str] = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "scope": " ".join(requested_scopes),
            "state": state,
        }
        if pkce:
            if code_challenge:
                params["code_challenge"] = code_challenge
            else:
                code_verifier, code_challenge = generate_pkce_pair()
                params["code_challenge"] = code_challenge
            params["code_challenge_method"] = "S256"
        query = urlencode(params)
        return f"https://{self.auth_host}/login/oauth/authorize?{query}"

    async def exchange_code(
        self,
        code: str,
        redirect_uri: str,
        *,
        state: str | None = None,
        pkce_verifier: str | None = None,
    ) -> dict[str, Any]:
        client_id = settings.github_client_id
        client_secret = settings.github_client_secret
        if not client_id or not client_secret:
            raise ProviderAuthenticationError(message="GitHub OAuth client is not configured")
        data: dict[str, str] = {
            "client_id": client_id,
            "client_secret": client_secret,
            "code": code,
            "redirect_uri": redirect_uri,
        }
        if pkce_verifier:
            data["code_verifier"] = pkce_verifier
        response = await self.http.request(
            "POST",
            f"https://{self.auth_host}/login/oauth/access_token",
            headers={"Accept": "application/json"},
            data=data,
        )
        if response.status_code == 429:
            raise ProviderRateLimited()
        if response.status_code >= 400:
            raise ProviderAuthenticationError()
        try:
            payload = response.json()
        except ValueError as exc:
            raise ProviderAuthenticationError() from exc
        if not payload.get("access_token"):
            raise ProviderAuthenticationError()
        returned_scopes = set(_parse_scopes(str(payload.get("scope", ""))))
        requested_scopes = set(_requested_scopes())
        if not returned_scopes or not returned_scopes.issubset(requested_scopes):
            raise ProviderAuthenticationError(message="GitHub OAuth scope validation failed")
        payload["scope"] = list(_requested_scopes())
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
        token = credentials.get("access_token")
        if not token:
            raise ProviderAuthenticationError()
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if action_key == "github.repository.read":
            owner = arguments["owner"]
            repo = arguments["repo"]
            response = await self.http.request(
                "GET", f"https://{self.api_host}/repos/{owner}/{repo}", headers=headers
            )
        elif action_key == "github.issue.read":
            owner = arguments["owner"]
            repo = arguments["repo"]
            number = arguments["number"]
            response = await self.http.request(
                "GET",
                f"https://{self.api_host}/repos/{owner}/{repo}/issues/{number}",
                headers=headers,
            )
        elif action_key == "github.pull_request.read":
            owner = arguments["owner"]
            repo = arguments["repo"]
            number = arguments["number"]
            response = await self.http.request(
                "GET",
                f"https://{self.api_host}/repos/{owner}/{repo}/pulls/{number}",
                headers=headers,
            )
        elif action_key == "github.issue_comment.write":
            owner = arguments["owner"]
            repo = arguments["repo"]
            number = arguments["number"]
            response = await self.http.request(
                "POST",
                f"https://{self.api_host}/repos/{owner}/{repo}/issues/{number}/comments",
                headers=headers,
                json={"body": arguments["body"]},
            )
        else:
            raise ProviderError(message="GitHub action is not implemented")
        if response.status_code == 401:
            raise ProviderAuthenticationError()
        if response.status_code == 429:
            raise ProviderRateLimited()
        if response.status_code >= 400:
            raise ProviderError(message="GitHub request failed")
        try:
            payload = response.json()
        except ValueError as exc:
            raise ProviderError(message="GitHub returned an invalid response") from exc
        return cast(dict[str, Any], redact(payload))

    def verify_webhook(
        self,
        raw_body: bytes,
        headers: dict[str, str],
        credentials: dict[str, Any],
    ) -> tuple[str, dict[str, Any]]:
        signature = headers.get("x-hub-signature-256", "")
        secret = credentials.get("webhook_secret")
        if not secret or not signature.startswith("sha256="):
            raise ProviderError(message="GitHub webhook secret is unavailable")
        expected = "sha256=" + hmac.new(str(secret).encode(), raw_body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, signature):
            raise ProviderError(message="GitHub webhook signature is invalid")
        try:
            payload = json.loads(raw_body.decode())
        except (UnicodeDecodeError, ValueError) as exc:
            raise ProviderError(message="GitHub webhook body is malformed") from exc
        if not isinstance(payload, dict):
            raise ProviderError(message="GitHub webhook body is malformed")
        event_id = headers.get("x-github-delivery")
        if not event_id:
            raise ProviderError(message="GitHub webhook event id is missing")
        try:
            event_id = str(UUID(event_id))
        except (ValueError, AttributeError) as exc:
            raise ProviderError(message="GitHub webhook event id is invalid") from exc
        repository = payload.get("repository")
        owner = repository.get("owner") if isinstance(repository, dict) else None
        provider_account_id = None
        if isinstance(owner, dict):
            provider_account_id = owner.get("id") or owner.get("login")
        return event_id, {
            "type": headers.get("x-github-event", "unknown"),
            "payload": payload,
            "provider_account_id": str(provider_account_id) if provider_account_id else None,
        }
