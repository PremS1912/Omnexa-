"""Tests for Phase 19: Google Search Console, Google Analytics, normalized observations, and SEO intelligence."""

from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select

from omnexa.domains.auth.models import Organization
from omnexa.domains.integrations.exceptions import (
    ProviderError,
)
from omnexa.domains.integrations.models import (
    IntegrationConnection,
    IntegrationDefinition,
)
from omnexa.domains.integrations.providers.google_analytics import GoogleAnalyticsAdapter
from omnexa.domains.integrations.providers.google_search_console import GoogleSearchConsoleAdapter
from omnexa.domains.seo.models import (
    SEOIssueModel,
    SEOMetricObservationModel,
    SEOPageModel,
)
from omnexa.domains.seo.repository import SEORepository
from omnexa.domains.seo.service import SEOService
from omnexa.jobs.worker import JobWorker

# ============================================================================
# 1. Google Search Console Provider Adapter Tests
# ============================================================================


def test_gsc_adapter_auth_url() -> None:
    adapter = GoogleSearchConsoleAdapter()
    with patch(
        "omnexa.domains.integrations.providers.google_search_console.settings"
    ) as mock_settings:
        mock_settings.google_search_console_client_id = "test-gsc-client"
        mock_settings.google_search_console_scopes = (
            "https://www.googleapis.com/auth/webmasters.readonly"
        )

        url = adapter.authorization_url("test-state", "https://app.omnexa.com/callback", pkce=True)
        assert "https://accounts.google.com/o/oauth2/v2/auth" in url
        assert "client_id=test-gsc-client" in url
        assert "state=test-state" in url
        assert "code_challenge=" in url


@pytest.mark.asyncio
async def test_gsc_adapter_exchange_and_refresh(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "omnexa.domains.integrations.executor._resolve_public_addresses",
        lambda host, port: ["141.163.216.236"],
    )

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/token":
            return httpx.Response(
                200,
                json={
                    "access_token": "gsc-access-token-123",
                    "refresh_token": "gsc-refresh-token-456",
                    "token_type": "Bearer",
                    "expires_in": 3600,
                },
            )
        return httpx.Response(404)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    adapter = GoogleSearchConsoleAdapter(client=client)

    with patch(
        "omnexa.domains.integrations.providers.google_search_console.settings"
    ) as mock_settings:
        mock_settings.google_search_console_client_id = "test-gsc-client"
        mock_settings.google_search_console_client_secret = "test-gsc-secret"

        creds = await adapter.exchange_code("test-code", "https://app.omnexa.com/callback")
        assert creds["access_token"] == "gsc-access-token-123"
        assert creds["refresh_token"] == "gsc-refresh-token-456"

        refreshed = await adapter.refresh(creds)
        assert refreshed["access_token"] == "gsc-access-token-123"


@pytest.mark.asyncio
async def test_gsc_adapter_execute_actions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "omnexa.domains.integrations.executor._resolve_public_addresses",
        lambda host, port: ["141.163.216.236"],
    )

    async def handler(request: httpx.Request) -> httpx.Response:
        url_str = str(request.url)
        if (
            "/webmasters/v3/sites" in url_str
            and "searchAnalytics" not in url_str
            and "sitemaps" not in url_str
        ):
            return httpx.Response(
                200,
                json={
                    "siteEntry": [
                        {"siteUrl": "https://example.com/", "permissionLevel": "siteOwner"}
                    ]
                },
            )
        if "searchAnalytics/query" in url_str:
            return httpx.Response(
                200,
                json={
                    "rows": [
                        {
                            "keys": ["2026-09-18", "best shoes"],
                            "clicks": 25,
                            "impressions": 500,
                            "ctr": 0.05,
                            "position": 3.2,
                        }
                    ],
                    "responseAggregationType": "byPage",
                },
            )
        if "urlInspection/index:inspect" in url_str:
            return httpx.Response(
                200,
                json={
                    "inspectionResult": {
                        "indexStatusResult": {
                            "verdict": "PASS",
                            "coverageState": "Submitted and indexed",
                            "indexingState": "INDEXING_ALLOWED",
                            "googleCanonical": "https://example.com/shoes",
                        }
                    }
                },
            )
        if "sitemaps" in url_str:
            return httpx.Response(
                200,
                json={"sitemap": [{"path": "https://example.com/sitemap.xml", "isPending": False}]},
            )
        return httpx.Response(404)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    adapter = GoogleSearchConsoleAdapter(client=client)
    creds = {"access_token": "test-token"}

    sites_res = await adapter.execute("conn-1", "gsc.sites.list", {}, creds)
    assert len(sites_res["sites"]) == 1

    query_res = await adapter.execute(
        "conn-1",
        "gsc.search_analytics.query",
        {"site_url": "https://example.com/", "start_date": "2026-09-01", "end_date": "2026-09-18"},
        creds,
    )
    assert len(query_res["rows"]) == 1
    assert query_res["rows"][0]["clicks"] == 25

    insp_res = await adapter.execute(
        "conn-1",
        "gsc.url_inspection.inspect",
        {"site_url": "https://example.com/", "inspection_url": "https://example.com/shoes"},
        creds,
    )
    assert insp_res["inspection_result"]["indexStatusResult"]["verdict"] == "PASS"

    sm_res = await adapter.execute(
        "conn-1", "gsc.sitemaps.list", {"site_url": "https://example.com/"}, creds
    )
    assert len(sm_res["sitemaps"]) == 1

    with pytest.raises(ProviderError, match="Webhooks not supported"):
        adapter.verify_webhook(b"{}", {}, creds)


# ============================================================================
# 2. Google Analytics (GA4) Provider Adapter Tests
# ============================================================================


def test_ga_adapter_auth_url() -> None:
    adapter = GoogleAnalyticsAdapter()
    with patch("omnexa.domains.integrations.providers.google_analytics.settings") as mock_settings:
        mock_settings.google_analytics_client_id = "test-ga-client"
        mock_settings.google_analytics_scopes = "https://www.googleapis.com/auth/analytics.readonly"

        url = adapter.authorization_url("ga-state", "https://app.omnexa.com/callback", pkce=True)
        assert "https://accounts.google.com/o/oauth2/v2/auth" in url
        assert "client_id=test-ga-client" in url
        assert "state=ga-state" in url


@pytest.mark.asyncio
async def test_ga_adapter_execute_actions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "omnexa.domains.integrations.executor._resolve_public_addresses",
        lambda host, port: ["141.163.216.236"],
    )

    async def handler(request: httpx.Request) -> httpx.Response:
        url_str = str(request.url)
        if "accountSummaries" in url_str:
            return httpx.Response(
                200,
                json={"accountSummaries": [{"account": "accounts/123", "displayName": "Org 1"}]},
            )
        if "runReport" in url_str:
            return httpx.Response(
                200,
                json={
                    "dimensionHeaders": [{"name": "date"}, {"name": "pagePath"}],
                    "metricHeaders": [{"name": "sessions"}, {"name": "activeUsers"}],
                    "rows": [
                        {
                            "dimensionValues": [{"value": "20260918"}, {"value": "/shoes"}],
                            "metricValues": [{"value": "150"}, {"value": "120"}],
                        }
                    ],
                    "rowCount": 1,
                },
            )
        return httpx.Response(404)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    adapter = GoogleAnalyticsAdapter(client=client)
    creds = {"access_token": "test-ga-token"}

    props = await adapter.execute("conn-1", "ga4.properties.list", {}, creds)
    assert len(props["account_summaries"]) == 1

    report = await adapter.execute(
        "conn-1",
        "ga4.reports.run",
        {"property_id": "123456", "start_date": "2026-09-01", "end_date": "2026-09-18"},
        creds,
    )
    assert report["row_count"] == 1
    assert len(report["rows"]) == 1

    with pytest.raises(ProviderError, match="Webhooks not supported"):
        adapter.verify_webhook(b"{}", {}, creds)


# ============================================================================
# 3. Repository and Timeseries Aggregation Tests
# ============================================================================


@pytest.mark.asyncio
async def test_seo_site_and_observations_repository(session: Any) -> None:
    repo = SEORepository(session)
    org_id = uuid4()

    # 1. Create site
    site = await repo.create_site(
        organization_id=org_id,
        site_url="https://example.com",
        display_name="Example Corp",
        gsc_site_url="sc-domain:example.com",
        ga_property_id="properties/9999",
    )
    assert site.id is not None
    assert site.site_url == "https://example.com"

    # 2. Get site
    fetched = await repo.get_site(org_id, site.id)
    assert fetched is not None
    assert fetched.display_name == "Example Corp"

    # 3. Save observations
    obs_list = [
        SEOMetricObservationModel(
            organization_id=org_id,
            site_id=site.id,
            entity_type="domain",
            entity_id="https://example.com",
            metric="clicks",
            value=100.0,
            time_bucket="2026-09-18",
            source="google_search_console",
        ),
        SEOMetricObservationModel(
            organization_id=org_id,
            site_id=site.id,
            entity_type="domain",
            entity_id="https://example.com",
            metric="impressions",
            value=2000.0,
            time_bucket="2026-09-18",
            source="google_search_console",
        ),
        SEOMetricObservationModel(
            organization_id=org_id,
            site_id=site.id,
            entity_type="query",
            entity_id="running sneakers",
            metric="clicks",
            value=45.0,
            time_bucket="2026-09-18",
            source="google_search_console",
        ),
        SEOMetricObservationModel(
            organization_id=org_id,
            site_id=site.id,
            entity_type="query",
            entity_id="running sneakers",
            metric="impressions",
            value=500.0,
            time_bucket="2026-09-18",
            source="google_search_console",
        ),
        SEOMetricObservationModel(
            organization_id=org_id,
            site_id=site.id,
            entity_type="landing_page",
            entity_id="https://example.com/shoes",
            metric="sessions",
            value=350.0,
            time_bucket="2026-09-18",
            source="google_analytics",
        ),
    ]
    await repo.save_metric_observations(obs_list)

    # 4. Query observations
    obs_rows, count = await repo.list_metric_observations(org_id, site_id=site.id)
    assert count == 5

    # 5. Timeseries aggregation
    ts = await repo.get_site_aggregated_timeseries(org_id, site.id, "2026-09-01", "2026-09-19")
    assert len(ts) == 1
    assert ts[0]["clicks"] == 145.0  # 100 domain + 45 query
    assert ts[0]["sessions"] == 350.0

    # 6. Top queries
    queries = await repo.get_top_queries(org_id, site.id, "2026-09-01", "2026-09-19")
    assert len(queries) == 1
    assert queries[0]["query"] == "running sneakers"
    assert queries[0]["clicks"] == 45.0
    assert queries[0]["ctr"] == 0.09

    # 7. Top landing pages
    lps = await repo.get_top_landing_pages(org_id, site.id, "2026-09-01", "2026-09-19")
    assert len(lps) == 1
    assert lps[0]["url"] == "https://example.com/shoes"
    assert lps[0]["sessions"] == 350.0


# ============================================================================
# 4. SEO Page Intelligence Service & Worker Sync Tests
# ============================================================================


@pytest.mark.asyncio
async def test_page_intelligence_service(session: Any) -> None:
    svc = SEOService(session)
    org_id = uuid4()

    # Create crawl with page and issue
    crawl = await svc.repository.create_crawl(org_id, "example.com", ["https://example.com"], {})
    page = SEOPageModel(
        crawl_id=crawl.id,
        organization_id=org_id,
        url="https://example.com/shoes",
        final_url="https://example.com/shoes",
        status_code=500,
        depth=1,
        is_indexable=False,
        title="Shoes Store",
    )
    session.add(page)
    await session.flush()

    issue = SEOIssueModel(
        crawl_id=crawl.id,
        organization_id=org_id,
        page_id=page.id,
        rule_id="sec.server_error",
        category="status",
        severity="critical",
        title="Internal Server Error 500",
        message="Page returned status 500",
        url="https://example.com/shoes",
        recommendation="Fix server error",
    )
    session.add(issue)

    # Create site
    site = await svc.repository.create_site(
        org_id, "https://example.com", "Example", default_crawl_id=crawl.id
    )

    # Add landing page observation with high sessions
    obs = SEOMetricObservationModel(
        organization_id=org_id,
        site_id=site.id,
        entity_type="landing_page",
        entity_id="https://example.com/shoes",
        metric="sessions",
        value=500.0,
        time_bucket=datetime.now(UTC).strftime("%Y-%m-%d"),
        source="google_analytics",
    )
    session.add(obs)
    await session.flush()

    # Get page intelligence
    report = await svc.get_page_intelligence(org_id, site.id)
    assert report.total_pages_analyzed == 1
    assert len(report.at_risk_pages) == 1
    assert report.at_risk_pages[0].opportunity_flag == "traffic_at_risk"
    assert report.at_risk_pages[0].critical_issues == 1
    assert report.at_risk_pages[0].sessions == 500.0


@pytest.mark.asyncio
async def test_worker_sync_handlers(session: Any) -> None:
    worker = JobWorker(lambda: session, worker_id="test-worker")
    org_id = uuid4()
    site_id = uuid4()

    with (
        patch.object(SEOService, "sync_gsc", return_value=12) as mock_gsc,
        patch.object(SEOService, "sync_ga", return_value=8) as mock_ga,
    ):
        job_gsc = type(
            "Job",
            (),
            {
                "organization_id": org_id,
                "type": "seo.gsc_sync",
                "payload": {"site_id": str(site_id), "days": 14},
            },
        )()
        res_gsc = await worker._execute(session, job_gsc, None)
        assert res_gsc["observations_synced"] == 12
        mock_gsc.assert_called_once()

        job_ga = type(
            "Job",
            (),
            {
                "organization_id": org_id,
                "type": "seo.ga_sync",
                "payload": {"site_id": str(site_id), "days": 14},
            },
        )()
        res_ga = await worker._execute(session, job_ga, None)
        assert res_ga["observations_synced"] == 8
        mock_ga.assert_called_once()


# ============================================================================
# 5. REST API & Multi-Tenant Isolation Tests
# ============================================================================


@pytest.mark.asyncio
async def test_seo_site_api_endpoints_and_isolation(async_client: AsyncClient) -> None:
    # Register Org A
    reg_a = await async_client.post(
        "/api/v1/auth/register",
        json={"email": f"orgA_site_{uuid4().hex[:6]}@example.com", "password": "password123"},
    )
    token_a = reg_a.json()["tokens"]["access_token"]
    headers_a = {"Authorization": f"Bearer {token_a}"}

    # Register Org B
    reg_b = await async_client.post(
        "/api/v1/auth/register",
        json={"email": f"orgB_site_{uuid4().hex[:6]}@example.com", "password": "password123"},
    )
    token_b = reg_b.json()["tokens"]["access_token"]
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # 1. Tenant A creates site
    create_res = await async_client.post(
        "/api/v1/seo/sites",
        headers=headers_a,
        json={
            "site_url": "https://tenant-a.com",
            "display_name": "Tenant A Site",
            "gsc_site_url": "sc-domain:tenant-a.com",
        },
    )
    assert create_res.status_code == 201
    site_a = create_res.json()
    site_a_id = site_a["id"]

    # 2. Tenant A lists sites
    list_res = await async_client.get("/api/v1/seo/sites", headers=headers_a)
    assert list_res.status_code == 200
    assert list_res.json()["total"] >= 1

    # 3. Tenant B cannot see Tenant A site in list
    list_b = await async_client.get("/api/v1/seo/sites", headers=headers_b)
    assert list_b.status_code == 200
    b_ids = [s["id"] for s in list_b.json()["items"]]
    assert site_a_id not in b_ids

    # 4. Tenant B cannot access Tenant A site by ID
    get_b = await async_client.get(f"/api/v1/seo/sites/{site_a_id}", headers=headers_b)
    assert get_b.status_code == 404

    # 5. Tenant A updates site
    patch_res = await async_client.patch(
        f"/api/v1/seo/sites/{site_a_id}",
        headers=headers_a,
        json={"display_name": "Tenant A Updated Site"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["display_name"] == "Tenant A Updated Site"

    # 6. Tenant B cannot update Tenant A site
    patch_b = await async_client.patch(
        f"/api/v1/seo/sites/{site_a_id}",
        headers=headers_b,
        json={"display_name": "Hacked"},
    )
    assert patch_b.status_code == 404

    # 7. Query performance & queries endpoints
    perf_res = await async_client.get(
        f"/api/v1/seo/sites/{site_a_id}/performance", headers=headers_a
    )
    assert perf_res.status_code == 200
    assert "summary" in perf_res.json()

    queries_res = await async_client.get(
        f"/api/v1/seo/sites/{site_a_id}/queries", headers=headers_a
    )
    assert queries_res.status_code == 200
    assert isinstance(queries_res.json(), list)

    lp_res = await async_client.get(
        f"/api/v1/seo/sites/{site_a_id}/landing-pages", headers=headers_a
    )
    assert lp_res.status_code == 200
    assert isinstance(lp_res.json(), list)

    pi_res = await async_client.get(
        f"/api/v1/seo/sites/{site_a_id}/page-intelligence", headers=headers_a
    )
    assert pi_res.status_code == 200
    assert "total_pages_analyzed" in pi_res.json()

    obs_res = await async_client.get(
        f"/api/v1/seo/observations?site_id={site_a_id}", headers=headers_a
    )
    assert obs_res.status_code == 200
    assert "items" in obs_res.json()

    # 8. Tenant B cannot delete Tenant A site
    del_b = await async_client.delete(f"/api/v1/seo/sites/{site_a_id}", headers=headers_b)
    assert del_b.status_code == 404

    # 9. Tenant A deletes site
    del_a = await async_client.delete(f"/api/v1/seo/sites/{site_a_id}", headers=headers_a)
    assert del_a.status_code == 204


async def _create_test_connection(session: Any, org_id: UUID, key: str) -> UUID:
    def_stmt = select(IntegrationDefinition).where(IntegrationDefinition.key == key)
    idef = (await session.execute(def_stmt)).scalar_one_or_none()
    if not idef:
        idef = IntegrationDefinition(
            key=key,
            display_name=key,
            authentication_type="oauth2",
            scopes=[],
            capabilities={},
            rate_limits={},
            webhook_support=False,
            documentation_url="https://example.com",
        )
        session.add(idef)
        await session.flush()
    conn = IntegrationConnection(
        organization_id=org_id,
        definition_id=idef.id,
        name=f"{key} connection",
        status="active",
        encrypted_credentials={"ciphertext": "abc", "nonce": "123"},
        credential_key_version="v1",
    )
    session.add(conn)
    await session.flush()
    return conn.id


@pytest.mark.asyncio
async def test_seo_sync_service_routines(session: Any) -> None:
    svc = SEOService(session)
    org = Organization(name="Test Org", slug=f"test-org-{uuid4().hex[:6]}")
    session.add(org)
    await session.flush()
    org_id = org.id

    gsc_conn_id = await _create_test_connection(session, org_id, "google_search_console")
    ga_conn_id = await _create_test_connection(session, org_id, "google_analytics")

    site = await svc.repository.create_site(
        org_id,
        "https://mysite.com",
        "My Site",
        gsc_connection_id=gsc_conn_id,
        gsc_site_url="sc-domain:mysite.com",
        ga_connection_id=ga_conn_id,
        ga_property_id="properties/777",
    )

    with patch(
        "omnexa.domains.integrations.service.IntegrationService.execute",
        new_callable=AsyncMock,
    ) as mock_exec:
        # Mock GSC execute
        mock_exec.side_effect = [
            {
                "rows": [
                    {
                        "keys": ["2026-09-18"],
                        "clicks": 10,
                        "impressions": 100,
                        "ctr": 0.1,
                        "position": 5.0,
                    }
                ]
            },
            {
                "rows": [
                    {
                        "keys": ["2026-09-18", "cloud platform"],
                        "clicks": 8,
                        "impressions": 80,
                        "ctr": 0.1,
                        "position": 4.5,
                    }
                ]
            },
            {
                "rows": [
                    {
                        "keys": ["2026-09-18", "https://mysite.com/cloud"],
                        "clicks": 8,
                        "impressions": 80,
                        "ctr": 0.1,
                        "position": 4.5,
                    }
                ]
            },
        ]

        count_gsc = await svc.sync_gsc(org_id, site.id, days=7)
        assert count_gsc == 12  # 4 domain + 4 query + 4 url metrics

        # Mock GA execute
        mock_exec.side_effect = [
            {
                "metric_headers": [
                    {"name": "sessions"},
                    {"name": "screenPageViews"},
                    {"name": "conversions"},
                ],
                "rows": [
                    {
                        "dimensionValues": [{"value": "20260918"}, {"value": "/cloud"}],
                        "metricValues": [{"value": "120"}, {"value": "250"}, {"value": "5"}],
                    }
                ],
            }
        ]

        count_ga = await svc.sync_ga(org_id, site.id, days=7)
        assert count_ga == 3


@pytest.mark.asyncio
async def test_seo_inspect_url_api(async_client: AsyncClient, session: Any) -> None:
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={"email": f"org_insp_{uuid4().hex[:6]}@example.com", "password": "password123"},
    )
    token = reg.json()["tokens"]["access_token"]
    org_id = UUID(reg.json()["organization"]["id"])
    headers = {"Authorization": f"Bearer {token}"}

    gsc_conn_id = await _create_test_connection(session, org_id, "google_search_console")
    await session.commit()

    # Create site
    site_res = await async_client.post(
        "/api/v1/seo/sites",
        headers=headers,
        json={
            "site_url": "https://example.com",
            "display_name": "Inspect Site",
            "gsc_connection_id": str(gsc_conn_id),
        },
    )
    assert site_res.status_code == 201
    site_id = site_res.json()["id"]

    with patch(
        "omnexa.domains.integrations.service.IntegrationService.execute",
        new_callable=AsyncMock,
    ) as mock_exec:
        mock_exec.return_value = {
            "inspection_result": {
                "indexStatusResult": {
                    "verdict": "PASS",
                    "coverageState": "Submitted and indexed",
                    "googleCanonical": "https://example.com/page",
                }
            }
        }
        res = await async_client.post(
            f"/api/v1/seo/sites/{site_id}/inspect-url?url=https://example.com/page",
            headers=headers,
        )
        assert res.status_code == 200
        data = res.json()
        assert data["verdict"] == "PASS"
        assert data["coverage_state"] == "Submitted and indexed"
        assert data["google_canonical"] == "https://example.com/page"
