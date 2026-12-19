"""P17/P19/P26 — adapters fail closed without credentials, honestly.

Wiring/config scope only (data-source mocks are another worker's):
definitions report configured/unavailable, start_oauth persists
nothing when unconfigured, and every provider adapter refuses to
build an authorization URL without its OAuth client id.
"""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import settings
from omnexa.domains.auth.models import Organization
from omnexa.domains.integrations.exceptions import ProviderAuthenticationError
from omnexa.domains.integrations.models import (
    IntegrationConnection,
    IntegrationOAuthState,
)
from omnexa.domains.integrations.providers.certinia import CertiniaAdapter
from omnexa.domains.integrations.providers.github import GitHubAdapter
from omnexa.domains.integrations.providers.google_analytics import (
    GoogleAnalyticsAdapter,
)
from omnexa.domains.integrations.providers.google_search_console import (
    GoogleSearchConsoleAdapter,
)
from omnexa.domains.integrations.providers.salesforce import SalesforceAdapter
from omnexa.domains.integrations.providers.slack import SlackAdapter
from omnexa.domains.integrations.service import (
    IntegrationService,
    provider_availability,
)

_CLIENT_ID_FIELDS = [
    "github_client_id",
    "slack_client_id",
    "salesforce_client_id",
    "certinia_client_id",
    "google_search_console_client_id",
    "google_analytics_client_id",
]
_CLIENT_SECRET_FIELDS = [f.replace("_client_id", "_client_secret") for f in _CLIENT_ID_FIELDS]


@pytest.fixture(autouse=True)
def _no_provider_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    for field in _CLIENT_ID_FIELDS + _CLIENT_SECRET_FIELDS:
        monkeypatch.setattr(settings, field, "")


@pytest.mark.parametrize(
    "adapter",
    [
        GitHubAdapter(),
        SlackAdapter(),
        SalesforceAdapter(),
        CertiniaAdapter(),
        GoogleSearchConsoleAdapter(),
        GoogleAnalyticsAdapter(),
    ],
)
def test_authorization_url_fails_closed_without_client_id(adapter: object) -> None:
    with pytest.raises(ProviderAuthenticationError):
        adapter.authorization_url(  # type: ignore[attr-defined]
            "state", "https://example.com/callback"
        )


def test_provider_availability_reports_missing_env_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configured, reason = provider_availability("salesforce")
    assert configured is False
    assert reason is not None
    assert "SALESFORCE_CLIENT_ID" in reason
    assert "SALESFORCE_CLIENT_SECRET" in reason

    monkeypatch.setattr(settings, "salesforce_client_id", "cid")
    monkeypatch.setattr(settings, "salesforce_client_secret", "shh")
    configured, reason = provider_availability("salesforce")
    assert configured is True
    assert reason is None

    configured, reason = provider_availability("nope")
    assert configured is False
    assert reason is not None and "Unknown" in reason


@pytest.mark.asyncio
async def test_start_oauth_unconfigured_persists_nothing(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "salesforce_redirect_uri", "https://example.com/callback")
    org = Organization(name="P17 Org", slug=f"p17-{uuid.uuid4().hex[:12]}")
    session.add(org)
    await session.flush()

    service = IntegrationService(session)
    with pytest.raises(ProviderAuthenticationError):
        await service.start_oauth(org.id, "salesforce", "SF", "https://example.com/callback")
    # Scope to this org: other tests commit rows to the shared test DB.
    connections = await session.scalar(
        select(func.count())
        .select_from(IntegrationConnection)
        .where(IntegrationConnection.organization_id == org.id)
    )
    states = await session.scalar(
        select(func.count())
        .select_from(IntegrationOAuthState)
        .where(IntegrationOAuthState.organization_id == org.id)
    )
    assert connections == 0
    assert states == 0


@pytest.mark.asyncio
async def test_definitions_report_honest_availability(
    async_client: AsyncClient,
) -> None:
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={"email": "defs@example.com", "password": "password123"},
    )
    token = reg.json()["tokens"]["access_token"]
    response = await async_client.get(
        "/api/v1/integrations", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200, response.text
    by_key = {d["key"]: d for d in response.json()}
    for key in (
        "github",
        "slack",
        "salesforce",
        "certinia",
        "google_search_console",
        "google_analytics",
    ):
        assert by_key[key]["configured"] is False, key
        assert "not configured" in by_key[key]["unavailable_reason"], key
