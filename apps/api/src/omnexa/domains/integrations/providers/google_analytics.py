"""Google Analytics (GA4) provider adapter."""

from __future__ import annotations

from typing import Any, cast
from urllib.parse import urlencode

import httpx

from omnexa.core.config import settings
from omnexa.domains.integrations.exceptions import (
    ActionValidationFailed,
    ProviderAuthenticationError,
    ProviderError,
    ProviderRateLimited,
)
from omnexa.domains.integrations.executor import SafeHttpClient, generate_pkce_pair
from omnexa.domains.integrations.registry import ProviderAdapter


def _requested_scopes() -> tuple[str, ...]:
    s = [x for x in settings.google_analytics_scopes.replace(",", " ").split() if x]
    if not s:
        raise ProviderAuthenticationError(message="GA4 scopes not configured")
    return tuple(dict.fromkeys(s))


class GoogleAnalyticsAdapter(ProviderAdapter):
    key = "google_analytics"
    auth_host = "accounts.google.com"
    token_host = "oauth2.googleapis.com"
    admin_api_host = "analyticsadmin.googleapis.com"
    data_api_host = "analyticsdata.googleapis.com"
    redirect_allowlist = frozenset(
        {
            "accounts.google.com",
            "oauth2.googleapis.com",
            "analyticsdata.googleapis.com",
            "analyticsadmin.googleapis.com",
            "www.googleapis.com",
            "googleapis.com",
        }
    )

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self.client = client
        self.http = SafeHttpClient(
            {self.auth_host, self.token_host, self.admin_api_host, self.data_api_host},
            client=client,
            integration_key=self.key,
        )

    def authorization_url(
        self,
        state: str,
        redirect_uri: str,
        *,
        pkce: bool = False,
        code_challenge: str | None = None,
    ) -> str:
        cid = settings.google_analytics_client_id
        if not cid:
            raise ProviderAuthenticationError(message="GA4 OAuth client not configured")
        params = {
            "client_id": cid,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(_requested_scopes()),
            "state": state,
            "access_type": "offline",
            "prompt": "consent",
        }
        if pkce:
            if not code_challenge:
                _, code_challenge = generate_pkce_pair()
            params["code_challenge"] = code_challenge
            params["code_challenge_method"] = "S256"
        return f"https://{self.auth_host}/o/oauth2/v2/auth?{urlencode(params)}"

    async def exchange_code(
        self,
        code: str,
        redirect_uri: str,
        *,
        state: str | None = None,
        pkce_verifier: str | None = None,
    ) -> dict[str, Any]:
        cid, sec = settings.google_analytics_client_id, settings.google_analytics_client_secret
        if not cid or not sec:
            raise ProviderAuthenticationError(message="GA4 OAuth client not configured")
        data = {
            "client_id": cid,
            "client_secret": sec,
            "code": code,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }
        if pkce_verifier:
            data["code_verifier"] = pkce_verifier
        res = await self.http.request(
            "POST",
            f"https://{self.token_host}/token",
            headers={
                "Accept": "application/json",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            data=data,
        )
        if res.status_code == 429:
            raise ProviderRateLimited(message="GA4 token exchange rate limited")
        if res.status_code >= 400:
            raise ProviderAuthenticationError(
                message=f"GA4 OAuth token exchange failed {res.status_code}"
            )
        p = cast(dict[str, Any], res.json())
        token = p.get("access_token")
        if not token:
            raise ProviderAuthenticationError(message="GA4 missing access token")
        c: dict[str, Any] = {
            "token": token,
            "access_token": token,
            "token_type": p.get("token_type", "Bearer"),
            "expires_in": p.get("expires_in", 3600),
            "scope": p.get("scope", ""),
        }
        if "refresh_token" in p:
            c["refresh_token"] = p["refresh_token"]
        return c

    async def refresh(self, credentials: dict[str, Any]) -> dict[str, Any]:
        ref_tok = credentials.get("refresh_token")
        if not ref_tok:
            raise ProviderAuthenticationError(message="GA4 refresh token missing")
        cid, sec = settings.google_analytics_client_id, settings.google_analytics_client_secret
        if not cid or not sec:
            raise ProviderAuthenticationError(message="GA4 OAuth client not configured")
        res = await self.http.request(
            "POST",
            f"https://{self.token_host}/token",
            headers={
                "Accept": "application/json",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            data={
                "client_id": cid,
                "client_secret": sec,
                "refresh_token": ref_tok,
                "grant_type": "refresh_token",
            },
        )
        if res.status_code == 429:
            raise ProviderRateLimited(message="GA4 token refresh rate limited")
        if res.status_code >= 400:
            raise ProviderAuthenticationError(message=f"GA4 token refresh failed {res.status_code}")
        p = cast(dict[str, Any], res.json())
        token = p.get("access_token")
        if not token:
            raise ProviderAuthenticationError(message="GA4 missing access token on refresh")
        u = dict(credentials)
        u["token"] = token
        u["access_token"] = token
        u["expires_in"] = p.get("expires_in", 3600)
        return u

    async def execute(
        self,
        connection_id: str,
        action_key: str,
        arguments: dict[str, Any],
        credentials: dict[str, Any],
    ) -> dict[str, Any]:
        token = credentials.get("access_token") or credentials.get("token")
        if not token:
            raise ProviderAuthenticationError(message="GA4 access token missing")
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

        if action_key == "ga4.properties.list":
            res = await self.http.request(
                "GET", f"https://{self.admin_api_host}/v1beta/accountSummaries", headers=headers
            )
            self._check(res, "ga4.properties.list")
            return {
                "account_summaries": cast(dict[str, Any], res.json()).get("accountSummaries", [])
            }

        if action_key == "ga4.reports.run":
            prop = str(arguments.get("property_id", "")).strip()
            if not prop:
                raise ActionValidationFailed(message="property_id is required")
            c_prop = prop.lstrip("/")
            fmt_prop = c_prop if c_prop.startswith("properties/") else f"properties/{c_prop}"
            s_date = str(arguments.get("start_date", "")).strip()
            e_date = str(arguments.get("end_date", "")).strip()
            if not s_date or not e_date:
                raise ActionValidationFailed(message="start_date and end_date are required")
            payload: dict[str, Any] = {
                "dateRanges": [{"startDate": s_date, "endDate": e_date}],
                "metrics": [
                    {"name": m}
                    for m in arguments.get(
                        "metrics", ["sessions", "activeUsers", "screenPageViews"]
                    )
                ],
                "dimensions": [
                    {"name": d} for d in arguments.get("dimensions", ["date", "pagePath"])
                ],
                "limit": min(int(arguments.get("limit", 1000)), 100000),
            }
            if arguments.get("dimension_filter"):
                payload["dimensionFilter"] = arguments["dimension_filter"]
            if arguments.get("metric_filter"):
                payload["metricFilter"] = arguments["metric_filter"]

            res = await self.http.request(
                "POST",
                f"https://{self.data_api_host}/v1beta/{fmt_prop}:runReport",
                headers=headers,
                json=payload,
            )
            self._check(res, "ga4.reports.run")
            d = cast(dict[str, Any], res.json())
            return {
                "dimension_headers": d.get("dimensionHeaders", []),
                "metric_headers": d.get("metricHeaders", []),
                "rows": d.get("rows", []),
                "row_count": d.get("rowCount", 0),
            }

        raise ActionValidationFailed(message=f"Unsupported action: {action_key}")

    def _check(self, res: httpx.Response, action: str) -> None:
        if res.status_code == 429:
            raise ProviderRateLimited(message=f"GA4 rate limited on {action}")
        if res.status_code in {401, 403}:
            raise ProviderAuthenticationError(
                message=f"GA4 auth failed on {action} ({res.status_code})"
            )
        if res.status_code >= 400:
            raise ProviderError(
                code="integration.provider_error",
                message=f"GA4 {action} failed with {res.status_code}",
            )

    def verify_webhook(
        self, raw_body: bytes, headers: dict[str, str], credentials: dict[str, Any]
    ) -> tuple[str, dict[str, Any]]:
        raise ProviderError(
            code="integration.webhook_unsupported", message="Webhooks not supported for GA4"
        )
