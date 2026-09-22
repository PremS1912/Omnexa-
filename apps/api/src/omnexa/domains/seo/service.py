"""SEO service providing business logic for technical audits and crawl comparison."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.integrations.service import IntegrationService
from omnexa.domains.jobs.schemas import JobCreate
from omnexa.domains.jobs.service import JobsService
from omnexa.domains.seo.client import SafeCrawlerClient
from omnexa.domains.seo.crawler import SEOCrawler
from omnexa.domains.seo.models import (
    SEOCrawlModel,
    SEOIssueModel,
    SEOLinkModel,
    SEOMetricObservationModel,
    SEOPageModel,
    SEOSiteConnectionModel,
    SEOUrlInspectionModel,
)
from omnexa.domains.seo.repository import SEORepository
from omnexa.domains.seo.schemas import (
    CrawlComparisonResponse,
    CrawlCreateRequest,
    LinkGraphResponse,
    SEOIssueResponse,
    SEOLandingPagePerformance,
    SEOPageIntelligenceItem,
    SEOPageIntelligenceResponse,
    SEOQueryPerformance,
    SEOSiteCreateRequest,
    SEOSitePerformanceResponse,
    SEOSiteSyncRequest,
    SEOSiteSyncResponse,
    SEOSiteUpdateRequest,
    SEOTimeSeriesPoint,
)


class SEOService:
    """Service layer for SEO crawling, graph metrics, and comparative diffing."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repository = SEORepository(session)

    async def start_crawl(
        self,
        organization_id: UUID,
        request: CrawlCreateRequest,
        *,
        run_now: bool = False,
        custom_client: SafeCrawlerClient | None = None,
    ) -> SEOCrawlModel:
        """Create an SEO crawl record and enqueue a background job (or run immediately if run_now is True)."""
        target_domain = request.target_domain.strip().lower()
        if target_domain.startswith(("http://", "https://")):
            parsed = urlparse(target_domain)
            domain_name = (parsed.hostname or target_domain).lower()
        else:
            domain_name = target_domain.split("/")[0]

        seed_urls = request.seed_urls or [f"https://{domain_name}"]
        config: dict[str, Any] = {
            "max_pages": request.max_pages,
            "max_depth": request.max_depth,
            "crawl_delay_ms": request.crawl_delay_ms,
            "max_concurrency": request.max_concurrency,
            "include_subdomains": request.include_subdomains,
            "exclude_patterns": request.exclude_patterns or [],
            "fetch_sitemaps": request.fetch_sitemaps,
            "respect_robots": request.respect_robots,
        }

        crawl = await self.repository.create_crawl(
            organization_id=organization_id,
            target_domain=domain_name,
            seed_urls=seed_urls,
            config=config,
        )

        jobs_service = JobsService(self.session)
        await jobs_service.create_job(
            organization_id=organization_id,
            job_create=JobCreate(
                type="seo.crawl",
                payload={
                    "crawl_id": str(crawl.id),
                    "target_domain": domain_name,
                    "seed_urls": seed_urls,
                    "config": config,
                },
            ),
        )

        if run_now:
            crawl = await self.run_crawl(
                organization_id=organization_id,
                crawl_id=crawl.id,
                custom_client=custom_client,
            )

        return crawl

    async def run_crawl(
        self,
        organization_id: UUID,
        crawl_id: UUID,
        *,
        custom_client: SafeCrawlerClient | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> SEOCrawlModel:
        """Execute the crawler for an existing crawl record and persist all findings."""
        crawl = await self.repository.get_crawl(organization_id, crawl_id)
        if not crawl:
            raise ValueError(f"Crawl {crawl_id} not found")

        await self.repository.update_crawl_status(organization_id, crawl_id, "running")

        config = crawl.config or {}
        crawler = SEOCrawler(
            target_domain=crawl.target_domain,
            seed_urls=list(crawl.seed_urls),
            max_pages=config.get("max_pages", 100),
            max_depth=config.get("max_depth", 5),
            crawl_delay_ms=config.get("crawl_delay_ms", 100),
            max_concurrency=config.get("max_concurrency", 4),
            include_subdomains=config.get("include_subdomains", True),
            exclude_patterns=config.get("exclude_patterns", []),
            fetch_sitemaps=config.get("fetch_sitemaps", True),
            respect_robots=config.get("respect_robots", True),
            client=custom_client,
        )

        try:
            result = await crawler.crawl(cancel_event=cancel_event)
            updated_crawl = await self.repository.save_crawl_results(
                organization_id=organization_id,
                crawl_id=crawl_id,
                result=result,
            )
            return updated_crawl or crawl
        except Exception as exc:
            await self.repository.update_crawl_status(
                organization_id, crawl_id, "failed", error_message=str(exc)
            )
            raise

    async def cancel_crawl(self, organization_id: UUID, crawl_id: UUID) -> SEOCrawlModel | None:
        return await self.repository.update_crawl_status(organization_id, crawl_id, "cancelled")

    async def delete_crawl(self, organization_id: UUID, crawl_id: UUID) -> bool:
        return await self.repository.delete_crawl(organization_id, crawl_id)

    async def get_crawl(self, organization_id: UUID, crawl_id: UUID) -> SEOCrawlModel | None:
        return await self.repository.get_crawl(organization_id, crawl_id)

    async def list_crawls(
        self,
        organization_id: UUID,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[SEOCrawlModel], int]:
        return await self.repository.list_crawls(organization_id, limit=limit, offset=offset)

    async def list_pages(
        self,
        organization_id: UUID,
        crawl_id: UUID,
        *,
        is_indexable: bool | None = None,
        status_code: int | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[SEOPageModel], int]:
        return await self.repository.list_pages(
            organization_id,
            crawl_id,
            is_indexable=is_indexable,
            status_code=status_code,
            search=search,
            limit=limit,
            offset=offset,
        )

    async def get_page(
        self,
        organization_id: UUID,
        crawl_id: UUID,
        page_id: UUID,
    ) -> SEOPageModel | None:
        return await self.repository.get_page(organization_id, crawl_id, page_id)

    async def list_links(
        self,
        organization_id: UUID,
        crawl_id: UUID,
        *,
        is_internal: bool | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[SEOLinkModel], int]:
        return await self.repository.list_links(
            organization_id,
            crawl_id,
            is_internal=is_internal,
            limit=limit,
            offset=offset,
        )

    async def list_issues(
        self,
        organization_id: UUID,
        crawl_id: UUID,
        *,
        severity: str | None = None,
        category: str | None = None,
        page_id: UUID | None = None,
        url: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[SEOIssueModel], int]:
        return await self.repository.list_issues(
            organization_id,
            crawl_id,
            severity=severity,
            category=category,
            url=url,
            limit=limit,
            offset=offset,
        )

    async def get_graph_metrics(
        self,
        organization_id: UUID,
        crawl_id: UUID,
    ) -> LinkGraphResponse | None:
        crawl = await self.repository.get_crawl(organization_id, crawl_id)
        if not crawl:
            return None

        pages_db = await self.repository.get_all_pages_for_crawl(organization_id, crawl_id)
        links_db = await self.repository.list_links(organization_id, crawl_id, limit=10000)

        # Build graph summary
        total_internal = sum(1 for link_item in links_db[0] if link_item.is_internal)
        total_external = sum(1 for link_item in links_db[0] if not link_item.is_internal)

        orphan_pages = [
            p.url
            for p in pages_db
            if p.inlinks_count == 0 and p.discovery_source in ("sitemap", "inlink", "orphan")
        ]

        pages_map = {p.url: p for p in pages_db}
        broken_links: list[dict[str, Any]] = []
        redirect_links: list[dict[str, Any]] = []
        for link_item in links_db[0]:
            if link_item.is_internal:
                target_p = pages_map.get(link_item.target_url) or pages_map.get(
                    link_item.target_url.rstrip("/")
                )
                if target_p:
                    if target_p.status_code >= 400 or target_p.crawl_error:
                        broken_links.append(
                            {
                                "source_url": link_item.source_url,
                                "target_url": link_item.target_url,
                                "anchor_text": link_item.anchor_text or "",
                                "status_code": target_p.status_code,
                                "error": target_p.crawl_error,
                            }
                        )
                    elif target_p.status_code in (301, 302, 303, 307, 308) or (
                        target_p.final_url
                        and target_p.final_url.rstrip("/") != link_item.target_url.rstrip("/")
                    ):
                        redirect_links.append(
                            {
                                "source_url": link_item.source_url,
                                "target_url": link_item.target_url,
                                "final_url": target_p.final_url,
                                "status_code": target_p.status_code,
                            }
                        )

        depth_dist: dict[int, int] = {}
        for p in pages_db:
            depth_dist[p.depth] = depth_dist.get(p.depth, 0) + 1

        top_inlinked = [
            {"url": p.url, "inlinks_count": p.inlinks_count, "title": p.title}
            for p in sorted(pages_db, key=lambda x: x.inlinks_count, reverse=True)[:20]
        ]

        return LinkGraphResponse(
            total_internal_links=total_internal,
            total_external_links=total_external,
            orphan_pages=orphan_pages,
            broken_internal_links=broken_links,
            redirect_internal_links=redirect_links,
            depth_distribution=depth_dist,
            top_inlinked_pages=top_inlinked,
        )

    async def compare_crawls(
        self,
        organization_id: UUID,
        crawl_a_id: UUID,
        crawl_b_id: UUID,
    ) -> CrawlComparisonResponse:
        """Compare two crawls for regression/improvement diffing."""
        crawl_a = await self.repository.get_crawl(organization_id, crawl_a_id)
        crawl_b = await self.repository.get_crawl(organization_id, crawl_b_id)
        if not crawl_a or not crawl_b:
            raise ValueError("One or both crawl IDs do not exist for this organization")

        issues_a = await self.repository.get_all_issues_for_crawl(organization_id, crawl_a_id)
        issues_b = await self.repository.get_all_issues_for_crawl(organization_id, crawl_b_id)

        pages_a = await self.repository.get_all_pages_for_crawl(organization_id, crawl_a_id)
        pages_b = await self.repository.get_all_pages_for_crawl(organization_id, crawl_b_id)

        urls_a = {p.url for p in pages_a}
        urls_b = {p.url for p in pages_b}

        pages_added = sorted(urls_b - urls_a)
        pages_removed = sorted(urls_a - urls_b)

        # Map issues by (rule_id, url)
        map_a = {(iss.rule_id, iss.url): iss for iss in issues_a}
        map_b = {(iss.rule_id, iss.url): iss for iss in issues_b}

        new_issue_keys = set(map_b.keys()) - set(map_a.keys())
        resolved_issue_keys = set(map_a.keys()) - set(map_b.keys())
        persisting_count = len(set(map_a.keys()) & set(map_b.keys()))

        new_issues = [SEOIssueResponse.model_validate(map_b[k]) for k in sorted(new_issue_keys)]
        resolved_issues = [
            SEOIssueResponse.model_validate(map_a[k]) for k in sorted(resolved_issue_keys)
        ]

        # Category score diffs
        cat_scores_a = crawl_a.category_scores or {}
        cat_scores_b = crawl_b.category_scores or {}
        all_cats = set(cat_scores_a.keys()) | set(cat_scores_b.keys())
        cat_diffs = {
            cat: round(cat_scores_b.get(cat, 100.0) - cat_scores_a.get(cat, 100.0), 1)
            for cat in all_cats
        }

        return CrawlComparisonResponse(
            crawl_a_id=crawl_a_id,
            crawl_b_id=crawl_b_id,
            score_diff=round(crawl_b.seo_score - crawl_a.seo_score, 1),
            pages_crawled_diff=crawl_b.total_urls_crawled - crawl_a.total_urls_crawled,
            issues_count_diff=crawl_b.total_issues_count - crawl_a.total_issues_count,
            new_issues=new_issues,
            resolved_issues=resolved_issues,
            persisting_issues_count=persisting_count,
            pages_added=pages_added,
            pages_removed=pages_removed,
            category_score_diffs=cat_diffs,
        )

    async def create_site(
        self, organization_id: UUID, request: SEOSiteCreateRequest
    ) -> SEOSiteConnectionModel:
        return await self.repository.create_site(
            organization_id=organization_id,
            site_url=request.site_url.strip(),
            display_name=request.display_name.strip(),
            gsc_connection_id=request.gsc_connection_id,
            gsc_site_url=request.gsc_site_url,
            ga_connection_id=request.ga_connection_id,
            ga_property_id=request.ga_property_id,
            default_crawl_id=request.default_crawl_id,
            metadata_json=request.metadata_json or {},
        )

    async def get_site(self, organization_id: UUID, site_id: UUID) -> SEOSiteConnectionModel | None:
        return await self.repository.get_site(organization_id, site_id)

    async def list_sites(
        self, organization_id: UUID, limit: int = 50, offset: int = 0
    ) -> tuple[list[SEOSiteConnectionModel], int]:
        return await self.repository.list_sites(organization_id, limit=limit, offset=offset)

    async def update_site(
        self, organization_id: UUID, site_id: UUID, request: SEOSiteUpdateRequest
    ) -> SEOSiteConnectionModel | None:
        site = await self.repository.get_site(organization_id, site_id)
        if not site:
            return None
        return await self.repository.update_site(
            site,
            display_name=request.display_name.strip() if request.display_name else None,
            gsc_connection_id=request.gsc_connection_id,
            gsc_site_url=request.gsc_site_url,
            ga_connection_id=request.ga_connection_id,
            ga_property_id=request.ga_property_id,
            default_crawl_id=request.default_crawl_id,
            metadata_json=request.metadata_json,
        )

    async def delete_site(self, organization_id: UUID, site_id: UUID) -> bool:
        return await self.repository.delete_site(organization_id, site_id)

    async def sync_site(
        self, organization_id: UUID, site_id: UUID, request: SEOSiteSyncRequest
    ) -> SEOSiteSyncResponse:
        site = await self.repository.get_site(organization_id, site_id)
        if not site:
            raise ValueError(f"Site {site_id} not found")

        jobs_service = JobsService(self.session)
        job_ids: list[UUID] = []

        if request.source in ("all", "gsc") and site.gsc_connection_id:
            gsc_job = await jobs_service.create_job(
                organization_id=organization_id,
                job_create=JobCreate(
                    type="seo.gsc_sync",
                    payload={"site_id": str(site.id), "days": request.days},
                ),
            )
            job_ids.append(gsc_job.id)

        if request.source in ("all", "ga") and site.ga_connection_id:
            ga_job = await jobs_service.create_job(
                organization_id=organization_id,
                job_create=JobCreate(
                    type="seo.ga_sync",
                    payload={"site_id": str(site.id), "days": request.days},
                ),
            )
            job_ids.append(ga_job.id)

        if not job_ids:
            return SEOSiteSyncResponse(
                job_ids=[],
                status="no_op",
                message="No active connections configured for requested sources",
            )

        await self.repository.update_site(site, sync_status="syncing", sync_error=None)
        return SEOSiteSyncResponse(
            job_ids=job_ids,
            status="queued",
            message=f"Enqueued {len(job_ids)} synchronization job(s)",
        )

    async def sync_gsc(
        self,
        organization_id: UUID,
        site_id: UUID,
        days: int = 28,
        *,
        cancel_event: asyncio.Event | None = None,
    ) -> int:
        site = await self.repository.get_site(organization_id, site_id)
        if not site or not site.gsc_connection_id:
            raise ValueError(f"Site {site_id} is not connected to Google Search Console")

        integration_svc = IntegrationService(self.session)
        target_url = site.gsc_site_url or site.site_url
        end_dt = datetime.now(UTC)
        start_dt = end_dt - timedelta(days=days)
        start_str = start_dt.strftime("%Y-%m-%d")
        end_str = end_dt.strftime("%Y-%m-%d")

        observations: list[SEOMetricObservationModel] = []
        try:
            # 1. Date level metrics
            res1 = await integration_svc.execute(
                organization_id=organization_id,
                connection_id=site.gsc_connection_id,
                action_key="gsc.search_analytics.query",
                arguments={
                    "site_url": target_url,
                    "start_date": start_str,
                    "end_date": end_str,
                    "dimensions": ["date"],
                },
                cancel_event=cancel_event,
            )
            for row in res1.get("rows", []):
                d_val = row.get("keys", [""])[0]
                prov = {"connection_id": str(site.gsc_connection_id), "source_site": target_url}
                for m in ("clicks", "impressions", "ctr", "position"):
                    if m in row:
                        observations.append(
                            SEOMetricObservationModel(
                                organization_id=organization_id,
                                site_id=site.id,
                                entity_type="domain",
                                entity_id=site.site_url,
                                metric=m,
                                value=float(row[m]),
                                time_bucket=d_val,
                                source="google_search_console",
                                confidence=1.0,
                                provenance=prov,
                            )
                        )

            # 2. Query level metrics
            res2 = await integration_svc.execute(
                organization_id=organization_id,
                connection_id=site.gsc_connection_id,
                action_key="gsc.search_analytics.query",
                arguments={
                    "site_url": target_url,
                    "start_date": start_str,
                    "end_date": end_str,
                    "dimensions": ["date", "query"],
                    "row_limit": 5000,
                },
                cancel_event=cancel_event,
            )
            for row in res2.get("rows", []):
                keys = row.get("keys", [])
                if len(keys) >= 2:
                    d_val, q_val = keys[0], keys[1]
                    prov = {"connection_id": str(site.gsc_connection_id)}
                    for m in ("clicks", "impressions", "ctr", "position"):
                        if m in row:
                            observations.append(
                                SEOMetricObservationModel(
                                    organization_id=organization_id,
                                    site_id=site.id,
                                    entity_type="query",
                                    entity_id=q_val,
                                    metric=m,
                                    value=float(row[m]),
                                    time_bucket=d_val,
                                    source="google_search_console",
                                    confidence=1.0,
                                    dimensions={"query": q_val},
                                    provenance=prov,
                                )
                            )

            # 3. Page level metrics
            res3 = await integration_svc.execute(
                organization_id=organization_id,
                connection_id=site.gsc_connection_id,
                action_key="gsc.search_analytics.query",
                arguments={
                    "site_url": target_url,
                    "start_date": start_str,
                    "end_date": end_str,
                    "dimensions": ["date", "page"],
                    "row_limit": 5000,
                },
                cancel_event=cancel_event,
            )
            for row in res3.get("rows", []):
                keys = row.get("keys", [])
                if len(keys) >= 2:
                    d_val, p_val = keys[0], keys[1]
                    prov = {"connection_id": str(site.gsc_connection_id)}
                    for m in ("clicks", "impressions", "ctr", "position"):
                        if m in row:
                            observations.append(
                                SEOMetricObservationModel(
                                    organization_id=organization_id,
                                    site_id=site.id,
                                    entity_type="url",
                                    entity_id=p_val,
                                    metric=m,
                                    value=float(row[m]),
                                    time_bucket=d_val,
                                    source="google_search_console",
                                    confidence=1.0,
                                    dimensions={"page": p_val},
                                    provenance=prov,
                                )
                            )

            await self.repository.save_metric_observations(observations)
            await self.repository.update_site(
                site,
                sync_status="completed",
                sync_error=None,
                last_synced_at=datetime.now(UTC).replace(tzinfo=None),
            )
            return len(observations)
        except Exception as exc:
            await self.repository.update_site(site, sync_status="failed", sync_error=str(exc))
            raise

    async def sync_ga(
        self,
        organization_id: UUID,
        site_id: UUID,
        days: int = 28,
        *,
        cancel_event: asyncio.Event | None = None,
    ) -> int:
        site = await self.repository.get_site(organization_id, site_id)
        if not site or not site.ga_connection_id or not site.ga_property_id:
            raise ValueError(f"Site {site_id} is not connected to Google Analytics")

        integration_svc = IntegrationService(self.session)
        end_dt = datetime.now(UTC)
        start_dt = end_dt - timedelta(days=days)
        start_str = start_dt.strftime("%Y-%m-%d")
        end_str = end_dt.strftime("%Y-%m-%d")

        observations: list[SEOMetricObservationModel] = []
        try:
            report_res = await integration_svc.execute(
                organization_id=organization_id,
                connection_id=site.ga_connection_id,
                action_key="ga4.reports.run",
                arguments={
                    "property_id": site.ga_property_id,
                    "start_date": start_str,
                    "end_date": end_str,
                    "metrics": [
                        "sessions",
                        "activeUsers",
                        "screenPageViews",
                        "bounceRate",
                        "conversions",
                    ],
                    "dimensions": ["date", "pagePath"],
                    "limit": 10000,
                },
                cancel_event=cancel_event,
            )

            headers = [h.get("name") for h in report_res.get("metric_headers", [])]
            for row in report_res.get("rows", []):
                dim_vals = [d.get("value", "") for d in row.get("dimensionValues", [])]
                if len(dim_vals) >= 2:
                    raw_date, path = dim_vals[0], dim_vals[1]
                    date_str = (
                        f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:]}"
                        if (len(raw_date) == 8 and raw_date.isdigit())
                        else raw_date
                    )
                    prov = {
                        "connection_id": str(site.ga_connection_id),
                        "property_id": site.ga_property_id,
                    }
                    metric_vals = [m.get("value", "0") for m in row.get("metricValues", [])]
                    for idx, val_str in enumerate(metric_vals):
                        if idx < len(headers):
                            m_name = headers[idx]
                            norm_name = {
                                "screenPageViews": "page_views",
                                "activeUsers": "active_users",
                                "bounceRate": "bounce_rate",
                            }.get(m_name, m_name)
                            try:
                                num_val = float(val_str)
                            except ValueError:
                                num_val = 0.0

                            observations.append(
                                SEOMetricObservationModel(
                                    organization_id=organization_id,
                                    site_id=site.id,
                                    entity_type="landing_page",
                                    entity_id=path,
                                    metric=norm_name,
                                    value=num_val,
                                    time_bucket=date_str,
                                    source="google_analytics",
                                    confidence=1.0,
                                    dimensions={"page_path": path},
                                    provenance=prov,
                                )
                            )

            await self.repository.save_metric_observations(observations)
            await self.repository.update_site(
                site,
                sync_status="completed",
                sync_error=None,
                last_synced_at=datetime.now(UTC).replace(tzinfo=None),
            )
            return len(observations)
        except Exception as exc:
            await self.repository.update_site(site, sync_status="failed", sync_error=str(exc))
            raise

    async def get_site_performance(
        self,
        organization_id: UUID,
        site_id: UUID,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> SEOSitePerformanceResponse:
        site = await self.repository.get_site(organization_id, site_id)
        if not site:
            raise ValueError(f"Site {site_id} not found")

        end_str = end_date or datetime.now(UTC).strftime("%Y-%m-%d")
        start_str = start_date or (datetime.now(UTC) - timedelta(days=28)).strftime("%Y-%m-%d")

        points_raw = await self.repository.get_site_aggregated_timeseries(
            organization_id, site_id, start_str, end_str
        )
        timeseries = [SEOTimeSeriesPoint(**p) for p in points_raw]

        tot_clicks = sum(p.clicks for p in timeseries)
        tot_impressions = sum(p.impressions for p in timeseries)
        tot_sessions = sum(p.sessions for p in timeseries)
        tot_conversions = sum(p.conversions for p in timeseries)
        avg_ctr = (tot_clicks / tot_impressions) if tot_impressions > 0 else 0.0
        pos_points = [p.position for p in timeseries if p.position > 0]
        avg_pos = sum(pos_points) / len(pos_points) if pos_points else 0.0

        summary = {
            "total_clicks": tot_clicks,
            "total_impressions": tot_impressions,
            "average_ctr": round(avg_ctr, 4),
            "average_position": round(avg_pos, 1),
            "total_sessions": tot_sessions,
            "total_conversions": tot_conversions,
        }

        return SEOSitePerformanceResponse(
            site_id=site.id,
            site_url=site.site_url,
            start_date=start_str,
            end_date=end_str,
            summary=summary,
            timeseries=timeseries,
        )

    async def get_site_queries(
        self,
        organization_id: UUID,
        site_id: UUID,
        start_date: str | None = None,
        end_date: str | None = None,
        limit: int = 50,
    ) -> list[SEOQueryPerformance]:
        site = await self.repository.get_site(organization_id, site_id)
        if not site:
            raise ValueError(f"Site {site_id} not found")

        end_str = end_date or datetime.now(UTC).strftime("%Y-%m-%d")
        start_str = start_date or (datetime.now(UTC) - timedelta(days=28)).strftime("%Y-%m-%d")

        raw = await self.repository.get_top_queries(
            organization_id, site_id, start_str, end_str, limit=limit
        )
        return [SEOQueryPerformance(**r) for r in raw]

    async def get_site_landing_pages(
        self,
        organization_id: UUID,
        site_id: UUID,
        start_date: str | None = None,
        end_date: str | None = None,
        limit: int = 50,
    ) -> list[SEOLandingPagePerformance]:
        site = await self.repository.get_site(organization_id, site_id)
        if not site:
            raise ValueError(f"Site {site_id} not found")

        end_str = end_date or datetime.now(UTC).strftime("%Y-%m-%d")
        start_str = start_date or (datetime.now(UTC) - timedelta(days=28)).strftime("%Y-%m-%d")

        raw = await self.repository.get_top_landing_pages(
            organization_id, site_id, start_str, end_str, limit=limit
        )
        return [SEOLandingPagePerformance(**r) for r in raw]

    async def get_page_intelligence(
        self,
        organization_id: UUID,
        site_id: UUID,
        crawl_id: UUID | None = None,
    ) -> SEOPageIntelligenceResponse:
        site = await self.repository.get_site(organization_id, site_id)
        if not site:
            raise ValueError(f"Site {site_id} not found")

        c_id = crawl_id or site.default_crawl_id
        pages_by_url: dict[str, SEOPageModel] = {}
        issues_by_url: dict[str, list[SEOIssueModel]] = {}
        if c_id:
            all_pages = await self.repository.get_all_pages_for_crawl(organization_id, c_id)
            all_issues = await self.repository.get_all_issues_for_crawl(organization_id, c_id)
            pages_by_url = {p.url: p for p in all_pages}
            for iss in all_issues:
                issues_by_url.setdefault(iss.url, []).append(iss)

        end_str = datetime.now(UTC).strftime("%Y-%m-%d")
        start_str = (datetime.now(UTC) - timedelta(days=28)).strftime("%Y-%m-%d")
        lp_raw = await self.repository.get_top_landing_pages(
            organization_id, site_id, start_str, end_str, limit=500
        )
        lp_map = {r["url"]: r for r in lp_raw}
        all_urls = set(pages_by_url.keys()) | set(lp_map.keys())

        high_impact_pages: list[SEOPageIntelligenceItem] = []
        opportunity_pages: list[SEOPageIntelligenceItem] = []
        at_risk_pages: list[SEOPageIntelligenceItem] = []

        for u in sorted(all_urls):
            page = pages_by_url.get(u)
            page_issues = issues_by_url.get(u, [])
            perf = lp_map.get(u, {})

            crit_count = sum(1 for iss in page_issues if iss.severity == "critical")
            high_count = sum(1 for iss in page_issues if iss.severity == "high")
            clicks = float(perf.get("clicks", 0.0))
            impressions = float(perf.get("impressions", 0.0))
            position = float(perf.get("position", 0.0))
            sessions = float(perf.get("sessions", 0.0))
            conversions = float(perf.get("conversions", 0.0))

            flag = "healthy"
            if (crit_count > 0 or (page and page.status_code >= 400)) and (
                sessions > 10 or clicks > 5
            ):
                flag = "traffic_at_risk"
            elif (crit_count > 0 or high_count > 0) and (impressions > 100 or clicks > 10):
                flag = "high_impact_issue"
            elif (
                impressions > 200
                and (clicks / impressions if impressions > 0 else 0) < 0.02
                and position <= 20
            ):
                flag = "low_ctr_high_impression"

            item = SEOPageIntelligenceItem(
                url=u,
                page_id=page.id if page else None,
                status_code=page.status_code if page else None,
                is_indexable=page.is_indexable if page else None,
                title=page.title if page else None,
                issues_count=len(page_issues),
                critical_issues=crit_count,
                high_issues=high_count,
                clicks=clicks,
                impressions=impressions,
                position=position,
                sessions=sessions,
                conversions=conversions,
                opportunity_flag=flag,
            )

            if flag == "traffic_at_risk":
                at_risk_pages.append(item)
            elif flag == "high_impact_issue":
                high_impact_pages.append(item)
            elif flag == "low_ctr_high_impression":
                opportunity_pages.append(item)

        return SEOPageIntelligenceResponse(
            site_id=site.id,
            total_pages_analyzed=len(all_urls),
            high_impact_pages=high_impact_pages,
            opportunity_pages=opportunity_pages,
            at_risk_pages=at_risk_pages,
        )

    async def inspect_url(
        self,
        organization_id: UUID,
        site_id: UUID,
        url: str,
    ) -> SEOUrlInspectionModel:
        site = await self.repository.get_site(organization_id, site_id)
        if not site or not site.gsc_connection_id:
            raise ValueError(f"Site {site_id} is not connected to Google Search Console")

        integration_svc = IntegrationService(self.session)
        target_site_url = site.gsc_site_url or site.site_url
        res = await integration_svc.execute(
            organization_id=organization_id,
            connection_id=site.gsc_connection_id,
            action_key="gsc.url_inspection.inspect",
            arguments={
                "site_url": target_site_url,
                "inspection_url": url,
            },
        )
        insp_res = res.get("inspection_result", {})
        idx_status = insp_res.get("indexStatusResult", {})
        mobile = insp_res.get("mobileUsabilityResult", {})

        inspection_record = SEOUrlInspectionModel(
            organization_id=organization_id,
            site_id=site.id,
            url=url,
            verdict=idx_status.get("verdict", "NEUTRAL"),
            coverage_state=idx_status.get("coverageState"),
            indexing_state=idx_status.get("indexingState"),
            robot_txt_state=idx_status.get("robotsTxtState"),
            page_fetch_state=idx_status.get("pageFetchState"),
            google_canonical=idx_status.get("googleCanonical"),
            user_canonical=idx_status.get("userCanonical"),
            mobile_usability_verdict=mobile.get("verdict"),
            raw_inspection=insp_res,
            inspected_at=datetime.now(UTC).replace(tzinfo=None),
        )
        await self.repository.save_url_inspections([inspection_record])
        return inspection_record

    async def list_observations(
        self,
        organization_id: UUID,
        *,
        site_id: UUID | None = None,
        entity_type: str | None = None,
        entity_id: str | None = None,
        metric: str | None = None,
        source: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[SEOMetricObservationModel], int]:
        return await self.repository.list_metric_observations(
            organization_id,
            site_id=site_id,
            entity_type=entity_type,
            entity_id=entity_id,
            metric=metric,
            source=source,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
            offset=offset,
        )
