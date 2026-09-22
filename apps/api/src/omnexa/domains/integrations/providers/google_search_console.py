"""Google Search Console provider adapter."""

from __future__ import annotations

from typing import Any, cast
from urllib.parse import quote, urlencode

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
    s = [x for x in settings.google_search_console_scopes.replace(",", " ").split() if x]
    if not s:
        raise ProviderAuthenticationError(message="GSC scopes not configured")
    return tuple(dict.fromkeys(s))


class GoogleSearchConsoleAdapter(ProviderAdapter):
    key = "google_search_console"
    auth_host = "accounts.google.com"
    token_host = "oauth2.googleapis.com"
    api_host = "www.googleapis.com"
    inspection_host = "searchconsole.googleapis.com"
    redirect_allowlist = frozenset(
        {
            "accounts.google.com",
            "oauth2.googleapis.com",
            "searchconsole.googleapis.com",
            "www.googleapis.com",
            "googleapis.com",
        }
    )

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self.client = client
        self.http = SafeHttpClient(
            {self.auth_host, self.token_host, self.api_host, self.inspection_host},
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
        cid = settings.google_search_console_client_id
        if not cid:
            raise ProviderAuthenticationError(message="GSC OAuth client not configured")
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
        cid, sec = (
            settings.google_search_console_client_id,
            settings.google_search_console_client_secret,
        )
        if not cid or not sec:
            raise ProviderAuthenticationError(message="GSC OAuth client not configured")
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
            raise ProviderRateLimited(message="GSC token exchange rate limited")
        if res.status_code >= 400:
            raise ProviderAuthenticationError(
                message=f"GSC OAuth token exchange failed {res.status_code}"
            )
        p = cast(dict[str, Any], res.json())
        token = p.get("access_token")
        if not token:
            raise ProviderAuthenticationError(message="GSC missing access token")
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
            raise ProviderAuthenticationError(message="GSC refresh token missing")
        cid, sec = (
            settings.google_search_console_client_id,
            settings.google_search_console_client_secret,
        )
        if not cid or not sec:
            raise ProviderAuthenticationError(message="GSC OAuth client not configured")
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
            raise ProviderRateLimited(message="GSC token refresh rate limited")
        if res.status_code >= 400:
            raise ProviderAuthenticationError(message=f"GSC token refresh failed {res.status_code}")
        p = cast(dict[str, Any], res.json())
        token = p.get("access_token")
        if not token:
            raise ProviderAuthenticationError(message="GSC missing access token on refresh")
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
            raise ProviderAuthenticationError(message="GSC access token missing")
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

        if action_key == "gsc.sites.list":
            res = await self.http.request(
                "GET", f"https://{self.api_host}/webmasters/v3/sites", headers=headers
            )
            self._check(res, "gsc.sites.list")
            return {"sites": cast(dict[str, Any], res.json()).get("siteEntry", [])}

        if action_key == "gsc.search_analytics.query":
            site = str(arguments.get("site_url", "")).strip()
            s_date = str(arguments.get("start_date", "")).strip()
            e_date = str(arguments.get("end_date", "")).strip()
            if not site or not s_date or not e_date:
                raise ActionValidationFailed(
                    message="site_url, start_date, and end_date are required"
                )
            payload: dict[str, Any] = {
                "startDate": s_date,
                "endDate": e_date,
                "dimensions": arguments.get("dimensions", ["query", "page"]),
                "rowLimit": min(int(arguments.get("row_limit", 1000)), 25000),
                "startRow": max(int(arguments.get("start_row", 0)), 0),
                "type": arguments.get("type", "web"),
            }
            if arguments.get("dimension_filter_groups"):
                payload["dimensionFilterGroups"] = arguments["dimension_filter_groups"]
            res = await self.http.request(
                "POST",
                f"https://{self.api_host}/webmasters/v3/sites/{quote(site, safe='')}/searchAnalytics/query",
                headers=headers,
                json=payload,
            )
            self._check(res, "gsc.search_analytics.query")
            d = cast(dict[str, Any], res.json())
            return {
                "rows": d.get("rows", []),
                "response_aggregation_type": d.get("responseAggregationType", "byPage"),
            }

        if action_key == "gsc.url_inspection.inspect":
            site = str(arguments.get("site_url", "")).strip()
            i_url = str(arguments.get("inspection_url", "")).strip()
            if not site or not i_url:
                raise ActionValidationFailed(message="site_url and inspection_url are required")
            payload = {
                "siteUrl": site,
                "inspectionUrl": i_url,
                "languageCode": str(arguments.get("language_code", "en")),
            }
            res = await self.http.request(
                "POST",
                f"https://{self.inspection_host}/v1/urlInspection/index:inspect",
                headers=headers,
                json=payload,
            )
            self._check(res, "gsc.url_inspection.inspect")
            return {
                "inspection_result": cast(dict[str, Any], res.json()).get("inspectionResult", {})
            }

        if action_key == "gsc.sitemaps.list":
            site = str(arguments.get("site_url", "")).strip()
            if not site:
                raise ActionValidationFailed(message="site_url is required")
            res = await self.http.request(
                "GET",
                f"https://{self.api_host}/webmasters/v3/sites/{quote(site, safe='')}/sitemaps",
                headers=headers,
            )
            self._check(res, "gsc.sitemaps.list")
            return {"sitemaps": cast(dict[str, Any], res.json()).get("sitemap", [])}

        raise ActionValidationFailed(message=f"Unsupported action: {action_key}")

    def _check(self, res: httpx.Response, action: str) -> None:
        if res.status_code == 429:
            raise ProviderRateLimited(message=f"GSC rate limited on {action}")
        if res.status_code in {401, 403}:
            raise ProviderAuthenticationError(
                message=f"GSC auth failed on {action} ({res.status_code})"
            )
        if res.status_code >= 400:
            raise ProviderError(
                code="integration.provider_error",
                message=f"GSC {action} failed with {res.status_code}",
            )

    def verify_webhook(
        self, raw_body: bytes, headers: dict[str, str], credentials: dict[str, Any]
    ) -> tuple[str, dict[str, Any]]:
        raise ProviderError(
            code="integration.webhook_unsupported", message="Webhooks not supported for GSC"
        )
