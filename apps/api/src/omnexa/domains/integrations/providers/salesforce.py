"""Salesforce provider adapter."""

from __future__ import annotations

import json
import re
from typing import Any, cast
from urllib.parse import urlencode, urlparse

import httpx

from omnexa.core.config import settings
from omnexa.domains.integrations.credentials import redact
from omnexa.domains.integrations.exceptions import (
    ActionValidationFailed,
    ProviderAuthenticationError,
    ProviderError,
    ProviderRateLimited,
)
from omnexa.domains.integrations.executor import SafeHttpClient, generate_pkce_pair
from omnexa.domains.integrations.registry import ProviderAdapter

_IDENTIFIER_RE = re.compile(r"^[a-zA-Z0-9_]+$")
_RECORD_ID_RE = re.compile(r"^[a-zA-Z0-9]{15,18}$")
_DISALLOWED_SOQL_KEYWORDS = (
    "insert",
    "update",
    "delete",
    "upsert",
    "merge",
    "undelete",
    "alter",
    "drop",
    "truncate",
    "create",
    "grant",
    "revoke",
)


def _parse_scopes(value: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(scope for scope in value.replace(",", " ").split() if scope))


def _requested_scopes() -> tuple[str, ...]:
    scopes = _parse_scopes(settings.salesforce_scopes)
    if not scopes:
        raise ProviderAuthenticationError(message="Salesforce OAuth scopes are not configured")
    return scopes


def _validate_instance_url(instance_url: str | None) -> str:
    if not instance_url or not isinstance(instance_url, str):
        raise ProviderAuthenticationError(message="Salesforce instance URL is missing")
    try:
        parsed = urlparse(instance_url)
    except ValueError as exc:
        raise ProviderError(
            code="integration.unsafe_url", message="Salesforce instance URL is invalid"
        ) from exc
    if parsed.scheme != "https" or not parsed.hostname:
        raise ProviderError(
            code="integration.unsafe_url", message="Salesforce instance URL must be HTTPS"
        )
    if parsed.username or parsed.password or parsed.fragment:
        raise ProviderError(
            code="integration.unsafe_url", message="Salesforce instance URL is invalid"
        )
    if parsed.port not in {None, 443}:
        raise ProviderError(
            code="integration.unsafe_url", message="Salesforce instance URL port is invalid"
        )
    host = parsed.hostname.lower()
    if not (
        host == "login.salesforce.com"
        or host == "test.salesforce.com"
        or host.endswith(".salesforce.com")
        or host.endswith(".force.com")
    ):
        raise ProviderError(
            code="integration.unsafe_url", message="Salesforce instance host is not permitted"
        )
    return f"https://{host}"


def _validate_soql_query(query: str) -> str:
    cleaned = query.strip()
    if not cleaned:
        raise ActionValidationFailed(message="SOQL query cannot be empty")
    first_word = cleaned.split()[0].lower()
    if first_word != "select":
        raise ActionValidationFailed(message="Only read-only SELECT queries are allowed in SOQL")
    if ";" in cleaned:
        raise ActionValidationFailed(message="Multiple statements are not permitted in SOQL query")
    tokens = set(re.findall(r"\b[a-zA-Z_]+\b", cleaned.lower()))
    for disallowed in _DISALLOWED_SOQL_KEYWORDS:
        if disallowed in tokens:
            raise ActionValidationFailed(message=f"Prohibited SOQL operation keyword: {disallowed}")
    return cleaned


class SalesforceAdapter(ProviderAdapter):
    key = "salesforce"
    auth_host = "login.salesforce.com"
    allowed_hosts = frozenset(
        {
            "login.salesforce.com",
            "test.salesforce.com",
            "*.salesforce.com",
            "*.force.com",
        }
    )
    redirect_allowlist = frozenset(
        {
            "salesforce.com",
            "force.com",
            "*.salesforce.com",
            "*.force.com",
        }
    )

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self.client = client
        self.http = SafeHttpClient(
            set(self.allowed_hosts),
            client=client,
            integration_key="salesforce",
        )

    def authorization_url(
        self,
        state: str,
        redirect_uri: str,
        *,
        pkce: bool = False,
        code_challenge: str | None = None,
    ) -> str:
        client_id = settings.salesforce_client_id
        if not client_id:
            raise ProviderAuthenticationError(message="Salesforce OAuth client is not configured")
        requested_scopes = _requested_scopes()
        params: dict[str, str] = {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "scope": " ".join(requested_scopes),
            "state": state,
        }
        if pkce:
            if code_challenge:
                params["code_challenge"] = code_challenge
            else:
                _, code_challenge = generate_pkce_pair()
                params["code_challenge"] = code_challenge
            params["code_challenge_method"] = "S256"
        query = urlencode(params)
        return f"https://{self.auth_host}/services/oauth2/authorize?{query}"

    async def exchange_code(
        self,
        code: str,
        redirect_uri: str,
        *,
        state: str | None = None,
        pkce_verifier: str | None = None,
    ) -> dict[str, Any]:
        client_id = settings.salesforce_client_id
        client_secret = settings.salesforce_client_secret
        if not client_id or not client_secret:
            raise ProviderAuthenticationError(message="Salesforce OAuth client is not configured")
        data: dict[str, str] = {
            "grant_type": "authorization_code",
            "client_id": client_id,
            "client_secret": client_secret,
            "code": code,
            "redirect_uri": redirect_uri,
        }
        if pkce_verifier:
            data["code_verifier"] = pkce_verifier
        response = await self.http.request(
            "POST",
            f"https://{self.auth_host}/services/oauth2/token",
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
        if not isinstance(payload, dict) or not payload.get("access_token"):
            raise ProviderAuthenticationError()
        instance_url = _validate_instance_url(payload.get("instance_url"))
        scopes_raw = payload.get("scope", "")
        scopes = _parse_scopes(scopes_raw) if isinstance(scopes_raw, str) else ()
        if not scopes:
            scopes = _requested_scopes()
        return {
            "access_token": payload["access_token"],
            "refresh_token": payload.get("refresh_token"),
            "instance_url": instance_url,
            "id": payload.get("id"),
            "signature": payload.get("signature"),
            "token_type": payload.get("token_type", "Bearer"),
            "issued_at": payload.get("issued_at"),
            "scope": list(scopes),
        }

    async def refresh(self, credentials: dict[str, Any]) -> dict[str, Any]:
        client_id = settings.salesforce_client_id
        client_secret = settings.salesforce_client_secret
        refresh_token = credentials.get("refresh_token")
        if not client_id or not client_secret or not refresh_token:
            raise ProviderAuthenticationError(message="Salesforce refresh credentials missing")
        data: dict[str, str] = {
            "grant_type": "refresh_token",
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": str(refresh_token),
        }
        response = await self.http.request(
            "POST",
            f"https://{self.auth_host}/services/oauth2/token",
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
        if not isinstance(payload, dict) or not payload.get("access_token"):
            raise ProviderAuthenticationError()
        updated = dict(credentials)
        updated["access_token"] = payload["access_token"]
        if payload.get("refresh_token"):
            updated["refresh_token"] = payload["refresh_token"]
        if payload.get("instance_url"):
            updated["instance_url"] = _validate_instance_url(payload["instance_url"])
        return updated

    async def execute(
        self,
        connection_id: str,
        action_key: str,
        arguments: dict[str, Any],
        credentials: dict[str, Any],
    ) -> dict[str, Any]:
        access_token = credentials.get("access_token")
        if not access_token:
            raise ProviderAuthenticationError(message="Salesforce access token is missing")
        instance_url = _validate_instance_url(credentials.get("instance_url"))
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
        }

        if action_key == "salesforce.object.describe":
            sobject = arguments.get("sobject", "")
            if not isinstance(sobject, str) or not _IDENTIFIER_RE.match(sobject):
                raise ActionValidationFailed(message="Invalid SObject name")
            response = await self.http.request(
                "GET",
                f"{instance_url}/services/data/v60.0/sobjects/{sobject}/describe",
                headers=headers,
            )
        elif action_key == "salesforce.record.read":
            sobject = arguments.get("sobject", "")
            record_id = arguments.get("record_id", "")
            if not isinstance(sobject, str) or not _IDENTIFIER_RE.match(sobject):
                raise ActionValidationFailed(message="Invalid SObject name")
            if not isinstance(record_id, str) or not _RECORD_ID_RE.match(record_id):
                raise ActionValidationFailed(message="Invalid Salesforce record ID")
            params = {}
            fields = arguments.get("fields")
            if fields:
                if not isinstance(fields, list) or not all(
                    isinstance(f, str) and _IDENTIFIER_RE.match(f) for f in fields
                ):
                    raise ActionValidationFailed(message="Invalid fields parameter")
                params["fields"] = ",".join(fields)
            response = await self.http.request(
                "GET",
                f"{instance_url}/services/data/v60.0/sobjects/{sobject}/{record_id}",
                headers=headers,
                params=params or None,
            )
        elif action_key == "salesforce.report.read":
            report_id = arguments.get("report_id", "")
            if not isinstance(report_id, str) or not _RECORD_ID_RE.match(report_id):
                raise ActionValidationFailed(message="Invalid Salesforce report ID")
            include_details = arguments.get("include_details", True)
            response = await self.http.request(
                "GET",
                f"{instance_url}/services/data/v60.0/analytics/reports/{report_id}",
                headers=headers,
                params={"includeDetails": "true" if include_details else "false"},
            )
        elif action_key == "salesforce.soql.query":
            raw_query = arguments.get("query", "")
            if not isinstance(raw_query, str):
                raise ActionValidationFailed(message="Invalid SOQL query string")
            query = _validate_soql_query(raw_query)
            response = await self.http.request(
                "GET",
                f"{instance_url}/services/data/v60.0/query",
                headers=headers,
                params={"q": query},
            )
        else:
            raise ProviderError(message="Salesforce action is not implemented")

        if response.status_code == 401:
            raise ProviderAuthenticationError()
        if response.status_code == 429:
            raise ProviderRateLimited()
        if response.status_code >= 400:
            raise ProviderError(message="Salesforce request failed")
        try:
            payload = response.json()
        except ValueError as exc:
            raise ProviderError(message="Salesforce returned an invalid response") from exc
        return cast(dict[str, Any], redact(payload))

    def verify_webhook(
        self,
        raw_body: bytes,
        headers: dict[str, str],
        credentials: dict[str, Any],
    ) -> tuple[str, dict[str, Any]]:
        try:
            payload = json.loads(raw_body.decode())
        except (UnicodeDecodeError, ValueError) as exc:
            raise ProviderError(message="Salesforce webhook body is malformed") from exc
        if not isinstance(payload, dict):
            raise ProviderError(message="Salesforce webhook body is malformed")
        event_id = (
            headers.get("x-salesforce-event-id") or payload.get("replayId") or payload.get("id")
        )
        if not event_id:
            raise ProviderError(message="Salesforce webhook event ID is missing")
        return str(event_id), {
            "type": payload.get("event", {}).get("type") or "salesforce.event",
            "payload": payload,
            "provider_account_id": credentials.get("id"),
        }
