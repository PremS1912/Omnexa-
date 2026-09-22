"""SEO domain database repository."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.seo.crawler import CrawlResult
from omnexa.domains.seo.models import (
    SEOCrawlModel,
    SEOIssueModel,
    SEOLinkModel,
    SEOMetricObservationModel,
    SEOPageModel,
    SEOSiteConnectionModel,
    SEOUrlInspectionModel,
)


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class SEORepository:
    """Async repository for SEO crawls, pages, links, and issues with multi-tenant isolation."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_crawl(
        self,
        organization_id: UUID,
        target_domain: str,
        seed_urls: list[str],
        config: dict[str, Any],
    ) -> SEOCrawlModel:
        crawl = SEOCrawlModel(
            organization_id=organization_id,
            target_domain=target_domain,
            seed_urls=seed_urls,
            config=config,
            status="queued",
            started_at=_utcnow(),
        )
        self.session.add(crawl)
        await self.session.flush()
        return crawl

    async def get_crawl(self, organization_id: UUID, crawl_id: UUID) -> SEOCrawlModel | None:
        stmt = select(SEOCrawlModel).where(
            SEOCrawlModel.id == crawl_id,
            SEOCrawlModel.organization_id == organization_id,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_crawls(
        self,
        organization_id: UUID,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[SEOCrawlModel], int]:
        count_stmt = select(func.count(SEOCrawlModel.id)).where(
            SEOCrawlModel.organization_id == organization_id
        )
        total = (await self.session.execute(count_stmt)).scalar() or 0

        stmt = (
            select(SEOCrawlModel)
            .where(SEOCrawlModel.organization_id == organization_id)
            .order_by(SEOCrawlModel.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self.session.execute(stmt)
        crawls = list(result.scalars().all())
        return crawls, total

    async def update_crawl_status(
        self,
        organization_id: UUID,
        crawl_id: UUID,
        status: str,
        error_message: str | None = None,
    ) -> SEOCrawlModel | None:
        crawl = await self.get_crawl(organization_id, crawl_id)
        if not crawl:
            return None
        crawl.status = status
        crawl.error_message = error_message
        if status in ("completed", "failed", "cancelled"):
            crawl.completed_at = _utcnow()
        crawl.updated_at = _utcnow()
        await self.session.flush()
        return crawl

    async def delete_crawl(self, organization_id: UUID, crawl_id: UUID) -> bool:
        crawl = await self.get_crawl(organization_id, crawl_id)
        if not crawl:
            return False
        await self.session.delete(crawl)
        await self.session.flush()
        return True

    async def save_crawl_results(
        self,
        organization_id: UUID,
        crawl_id: UUID,
        result: CrawlResult,
    ) -> SEOCrawlModel | None:
        crawl = await self.get_crawl(organization_id, crawl_id)
        if not crawl:
            return None

        crawl.status = result.status
        crawl.total_urls_found = result.total_urls_found
        crawl.total_urls_crawled = result.total_urls_crawled
        crawl.total_pages_indexable = sum(1 for p in result.pages if p.is_indexable)
        crawl.total_issues_count = len(result.issues)
        crawl.seo_score = result.seo_score
        crawl.category_scores = result.category_scores
        crawl.summary = result.summary
        crawl.completed_at = _utcnow()
        crawl.error_message = result.error_message
        crawl.updated_at = _utcnow()

        # Save pages
        page_id_map: dict[str, UUID] = {}
        for p in result.pages:
            page_data = {
                "open_graph": p.open_graph,
                "twitter_cards": p.twitter_cards,
                "structured_data_blocks": p.structured_data_blocks,
                "text_preview": p.text_preview,
            }
            page_model = SEOPageModel(
                crawl_id=crawl_id,
                organization_id=organization_id,
                url=p.url,
                final_url=p.final_url,
                status_code=p.status_code,
                depth=p.depth,
                is_indexable=p.is_indexable,
                indexability_reason=p.indexability_reason,
                canonical_url=p.canonical_url,
                title=p.title,
                title_length=p.title_length,
                meta_description=p.meta_description,
                meta_description_length=p.meta_description_length,
                word_count=p.word_count,
                response_time_ms=p.response_time_ms,
                content_type=p.content_type,
                content_hash=p.content_hash,
                inlinks_count=p.inlinks_count,
                outlinks_count=len(p.links_out_internal) + len(p.links_out_external),
                h1_count=p.h1_count,
                headings=[{"level": h.level, "text": h.text} for h in p.headings],
                meta_robots=p.meta_robots,
                x_robots_tag=p.x_robots_tag,
                images_count=len(p.images),
                images_missing_alt_count=p.images_missing_alt_count,
                structured_data_types=p.structured_data_types,
                hreflang_tags=p.hreflang_tags,
                discovery_source=p.discovery_source,
                crawl_error=p.crawl_error,
                page_data=page_data,
            )
            self.session.add(page_model)
            await self.session.flush()
            page_id_map[p.url] = page_model.id

        # Save links
        for link_item in result.links:
            link_model = SEOLinkModel(
                crawl_id=crawl_id,
                organization_id=organization_id,
                source_url=link_item.target_url,
                target_url=link_item.target_url,
                anchor_text=link_item.anchor_text,
                is_internal=link_item.is_internal,
                is_nofollow=link_item.is_nofollow,
                link_type=link_item.link_type,
            )
            self.session.add(link_model)

        # Save issues
        for iss in result.issues:
            p_id = page_id_map.get(iss.url)
            issue_model = SEOIssueModel(
                crawl_id=crawl_id,
                organization_id=organization_id,
                page_id=p_id,
                rule_id=iss.rule_id,
                category=iss.category,
                severity=iss.severity,
                title=iss.title,
                message=iss.message,
                url=iss.url,
                evidence=iss.evidence,
                recommendation=iss.recommendation,
            )
            self.session.add(issue_model)

        await self.session.flush()
        return crawl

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
        filters = [
            SEOPageModel.organization_id == organization_id,
            SEOPageModel.crawl_id == crawl_id,
        ]
        if is_indexable is not None:
            filters.append(SEOPageModel.is_indexable == is_indexable)
        if status_code is not None:
            filters.append(SEOPageModel.status_code == status_code)
        if search:
            filters.append(SEOPageModel.url.ilike(f"%{search}%"))

        count_stmt = select(func.count(SEOPageModel.id)).where(*filters)
        total = (await self.session.execute(count_stmt)).scalar() or 0

        stmt = (
            select(SEOPageModel)
            .where(*filters)
            .order_by(SEOPageModel.depth.asc(), SEOPageModel.url.asc())
            .limit(limit)
            .offset(offset)
        )
        rows = (await self.session.execute(stmt)).scalars().all()
        return list(rows), total

    async def get_page(
        self,
        organization_id: UUID,
        crawl_id: UUID,
        page_id: UUID,
    ) -> SEOPageModel | None:
        stmt = select(SEOPageModel).where(
            SEOPageModel.id == page_id,
            SEOPageModel.crawl_id == crawl_id,
            SEOPageModel.organization_id == organization_id,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_links(
        self,
        organization_id: UUID,
        crawl_id: UUID,
        *,
        is_internal: bool | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[SEOLinkModel], int]:
        filters = [
            SEOLinkModel.organization_id == organization_id,
            SEOLinkModel.crawl_id == crawl_id,
        ]
        if is_internal is not None:
            filters.append(SEOLinkModel.is_internal == is_internal)

        count_stmt = select(func.count(SEOLinkModel.id)).where(*filters)
        total = (await self.session.execute(count_stmt)).scalar() or 0

        stmt = select(SEOLinkModel).where(*filters).limit(limit).offset(offset)
        rows = (await self.session.execute(stmt)).scalars().all()
        return list(rows), total

    async def list_issues(
        self,
        organization_id: UUID,
        crawl_id: UUID,
        *,
        severity: str | None = None,
        category: str | None = None,
        url: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[SEOIssueModel], int]:
        filters = [
            SEOIssueModel.organization_id == organization_id,
            SEOIssueModel.crawl_id == crawl_id,
        ]
        if severity:
            filters.append(SEOIssueModel.severity == severity)
        if category:
            filters.append(SEOIssueModel.category == category)
        if url:
            filters.append(SEOIssueModel.url.ilike(f"%{url}%"))

        count_stmt = select(func.count(SEOIssueModel.id)).where(*filters)
        total = (await self.session.execute(count_stmt)).scalar() or 0

        stmt = (
            select(SEOIssueModel)
            .where(*filters)
            .order_by(SEOIssueModel.severity.asc())
            .limit(limit)
            .offset(offset)
        )
        rows = (await self.session.execute(stmt)).scalars().all()
        return list(rows), total

    async def get_all_issues_for_crawl(
        self,
        organization_id: UUID,
        crawl_id: UUID,
    ) -> list[SEOIssueModel]:
        stmt = select(SEOIssueModel).where(
            SEOIssueModel.organization_id == organization_id,
            SEOIssueModel.crawl_id == crawl_id,
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_all_pages_for_crawl(
        self,
        organization_id: UUID,
        crawl_id: UUID,
    ) -> list[SEOPageModel]:
        stmt = select(SEOPageModel).where(
            SEOPageModel.organization_id == organization_id,
            SEOPageModel.crawl_id == crawl_id,
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def create_site(
        self,
        organization_id: UUID,
        site_url: str,
        display_name: str,
        *,
        gsc_connection_id: UUID | None = None,
        gsc_site_url: str | None = None,
        ga_connection_id: UUID | None = None,
        ga_property_id: str | None = None,
        default_crawl_id: UUID | None = None,
        metadata_json: dict[str, Any] | None = None,
    ) -> SEOSiteConnectionModel:
        site = SEOSiteConnectionModel(
            organization_id=organization_id,
            site_url=site_url,
            display_name=display_name,
            gsc_connection_id=gsc_connection_id,
            gsc_site_url=gsc_site_url,
            ga_connection_id=ga_connection_id,
            ga_property_id=ga_property_id,
            default_crawl_id=default_crawl_id,
            metadata_json=metadata_json or {},
        )
        self.session.add(site)
        await self.session.flush()
        return site

    async def get_site(self, organization_id: UUID, site_id: UUID) -> SEOSiteConnectionModel | None:
        stmt = select(SEOSiteConnectionModel).where(
            SEOSiteConnectionModel.id == site_id,
            SEOSiteConnectionModel.organization_id == organization_id,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_site_by_url(
        self, organization_id: UUID, site_url: str
    ) -> SEOSiteConnectionModel | None:
        stmt = select(SEOSiteConnectionModel).where(
            SEOSiteConnectionModel.site_url == site_url,
            SEOSiteConnectionModel.organization_id == organization_id,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_sites(
        self, organization_id: UUID, limit: int = 50, offset: int = 0
    ) -> tuple[list[SEOSiteConnectionModel], int]:
        count_stmt = select(func.count(SEOSiteConnectionModel.id)).where(
            SEOSiteConnectionModel.organization_id == organization_id
        )
        total = (await self.session.execute(count_stmt)).scalar() or 0
        stmt = (
            select(SEOSiteConnectionModel)
            .where(SEOSiteConnectionModel.organization_id == organization_id)
            .order_by(SEOSiteConnectionModel.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        rows = (await self.session.execute(stmt)).scalars().all()
        return list(rows), total

    async def update_site(
        self,
        site: SEOSiteConnectionModel,
        *,
        display_name: str | None = None,
        gsc_connection_id: UUID | None = None,
        gsc_site_url: str | None = None,
        ga_connection_id: UUID | None = None,
        ga_property_id: str | None = None,
        default_crawl_id: UUID | None = None,
        sync_status: str | None = None,
        sync_error: str | None = None,
        last_synced_at: datetime | None = None,
        metadata_json: dict[str, Any] | None = None,
    ) -> SEOSiteConnectionModel:
        if display_name is not None:
            site.display_name = display_name
        if gsc_connection_id is not None:
            site.gsc_connection_id = gsc_connection_id
        if gsc_site_url is not None:
            site.gsc_site_url = gsc_site_url
        if ga_connection_id is not None:
            site.ga_connection_id = ga_connection_id
        if ga_property_id is not None:
            site.ga_property_id = ga_property_id
        if default_crawl_id is not None:
            site.default_crawl_id = default_crawl_id
        if sync_status is not None:
            site.sync_status = sync_status
        if sync_error is not None:
            site.sync_error = sync_error
        if last_synced_at is not None:
            site.last_synced_at = last_synced_at
        if metadata_json is not None:
            site.metadata_json = metadata_json
        site.updated_at = _utcnow()
        await self.session.flush()
        return site

    async def delete_site(self, organization_id: UUID, site_id: UUID) -> bool:
        site = await self.get_site(organization_id, site_id)
        if not site:
            return False
        await self.session.delete(site)
        await self.session.flush()
        return True

    async def save_metric_observations(self, observations: list[SEOMetricObservationModel]) -> None:
        for obs in observations:
            self.session.add(obs)
        await self.session.flush()

    async def list_metric_observations(
        self,
        organization_id: UUID,
        *,
        site_id: UUID | None = None,
        entity_type: str | None = None,
        entity_id: str | None = None,
        metric: str | None = None,
        source: str | None = None,
        time_bucket: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[SEOMetricObservationModel], int]:
        filters = [SEOMetricObservationModel.organization_id == organization_id]
        if site_id is not None:
            filters.append(SEOMetricObservationModel.site_id == site_id)
        if entity_type is not None:
            filters.append(SEOMetricObservationModel.entity_type == entity_type)
        if entity_id is not None:
            filters.append(SEOMetricObservationModel.entity_id == entity_id)
        if metric is not None:
            filters.append(SEOMetricObservationModel.metric == metric)
        if source is not None:
            filters.append(SEOMetricObservationModel.source == source)
        if time_bucket is not None:
            filters.append(SEOMetricObservationModel.time_bucket == time_bucket)
        if start_date is not None:
            filters.append(SEOMetricObservationModel.time_bucket >= start_date)
        if end_date is not None:
            filters.append(SEOMetricObservationModel.time_bucket <= end_date)

        count_stmt = select(func.count(SEOMetricObservationModel.id)).where(*filters)
        total = (await self.session.execute(count_stmt)).scalar() or 0
        stmt = (
            select(SEOMetricObservationModel)
            .where(*filters)
            .order_by(SEOMetricObservationModel.time_bucket.desc())
            .limit(limit)
            .offset(offset)
        )
        rows = (await self.session.execute(stmt)).scalars().all()
        return list(rows), total

    async def get_site_aggregated_timeseries(
        self,
        organization_id: UUID,
        site_id: UUID,
        start_date: str,
        end_date: str,
    ) -> list[dict[str, Any]]:
        stmt = (
            select(
                SEOMetricObservationModel.time_bucket,
                SEOMetricObservationModel.metric,
                func.sum(SEOMetricObservationModel.value).label("total_val"),
                func.avg(SEOMetricObservationModel.value).label("avg_val"),
            )
            .where(
                SEOMetricObservationModel.organization_id == organization_id,
                SEOMetricObservationModel.site_id == site_id,
                SEOMetricObservationModel.time_bucket >= start_date,
                SEOMetricObservationModel.time_bucket <= end_date,
            )
            .group_by(
                SEOMetricObservationModel.time_bucket,
                SEOMetricObservationModel.metric,
            )
            .order_by(SEOMetricObservationModel.time_bucket.asc())
        )
        rows = (await self.session.execute(stmt)).all()
        by_date: dict[str, dict[str, float]] = {}
        for bucket, metric_name, total_val, avg_val in rows:
            if bucket not in by_date:
                by_date[bucket] = {
                    "clicks": 0.0,
                    "impressions": 0.0,
                    "ctr": 0.0,
                    "position": 0.0,
                    "sessions": 0.0,
                    "active_users": 0.0,
                    "page_views": 0.0,
                    "bounce_rate": 0.0,
                    "conversions": 0.0,
                }
            if metric_name in {"position", "ctr", "bounce_rate"}:
                by_date[bucket][metric_name] = float(avg_val or 0.0)
            else:
                by_date[bucket][metric_name] = float(total_val or 0.0)

        result: list[dict[str, Any]] = []
        for bucket in sorted(by_date.keys()):
            data = by_date[bucket]
            result.append({"time_bucket": bucket, **data})
        return result

    async def get_top_queries(
        self,
        organization_id: UUID,
        site_id: UUID,
        start_date: str,
        end_date: str,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        stmt = (
            select(
                SEOMetricObservationModel.entity_id.label("query"),
                SEOMetricObservationModel.metric,
                func.sum(SEOMetricObservationModel.value).label("total_val"),
                func.avg(SEOMetricObservationModel.value).label("avg_val"),
            )
            .where(
                SEOMetricObservationModel.organization_id == organization_id,
                SEOMetricObservationModel.site_id == site_id,
                SEOMetricObservationModel.entity_type == "query",
                SEOMetricObservationModel.time_bucket >= start_date,
                SEOMetricObservationModel.time_bucket <= end_date,
            )
            .group_by(
                SEOMetricObservationModel.entity_id,
                SEOMetricObservationModel.metric,
            )
        )
        rows = (await self.session.execute(stmt)).all()
        by_query: dict[str, dict[str, float]] = {}
        for q, metric_name, total_val, avg_val in rows:
            if q not in by_query:
                by_query[q] = {"clicks": 0.0, "impressions": 0.0, "ctr": 0.0, "position": 0.0}
            if metric_name in {"position", "ctr"}:
                by_query[q][metric_name] = float(avg_val or 0.0)
            else:
                by_query[q][metric_name] = float(total_val or 0.0)

        for stats in by_query.values():
            if stats["impressions"] > 0 and stats["ctr"] == 0.0:
                stats["ctr"] = round(stats["clicks"] / stats["impressions"], 4)

        sorted_queries = sorted(
            [{"query": q, **stats} for q, stats in by_query.items()],
            key=lambda x: (x["clicks"], x["impressions"]),
            reverse=True,
        )
        return sorted_queries[:limit]

    async def get_top_landing_pages(
        self,
        organization_id: UUID,
        site_id: UUID,
        start_date: str,
        end_date: str,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        stmt = (
            select(
                SEOMetricObservationModel.entity_id.label("url"),
                SEOMetricObservationModel.metric,
                func.sum(SEOMetricObservationModel.value).label("total_val"),
                func.avg(SEOMetricObservationModel.value).label("avg_val"),
            )
            .where(
                SEOMetricObservationModel.organization_id == organization_id,
                SEOMetricObservationModel.site_id == site_id,
                SEOMetricObservationModel.entity_type.in_(["url", "landing_page"]),
                SEOMetricObservationModel.time_bucket >= start_date,
                SEOMetricObservationModel.time_bucket <= end_date,
            )
            .group_by(
                SEOMetricObservationModel.entity_id,
                SEOMetricObservationModel.metric,
            )
        )
        rows = (await self.session.execute(stmt)).all()
        by_url: dict[str, dict[str, float]] = {}
        for u, metric_name, total_val, avg_val in rows:
            if u not in by_url:
                by_url[u] = {
                    "clicks": 0.0,
                    "impressions": 0.0,
                    "ctr": 0.0,
                    "position": 0.0,
                    "sessions": 0.0,
                    "bounce_rate": 0.0,
                    "conversions": 0.0,
                }
            if metric_name in {"position", "ctr", "bounce_rate"}:
                by_url[u][metric_name] = float(avg_val or 0.0)
            else:
                by_url[u][metric_name] = float(total_val or 0.0)

        for stats in by_url.values():
            if stats["impressions"] > 0 and stats["ctr"] == 0.0:
                stats["ctr"] = round(stats["clicks"] / stats["impressions"], 4)

        sorted_urls = sorted(
            [{"url": u, **stats} for u, stats in by_url.items()],
            key=lambda x: (x["sessions"], x["clicks"], x["impressions"]),
            reverse=True,
        )
        return sorted_urls[:limit]

    async def save_url_inspections(self, inspections: list[SEOUrlInspectionModel]) -> None:
        for ins in inspections:
            self.session.add(ins)
        await self.session.flush()

    async def get_url_inspection(
        self, organization_id: UUID, url: str
    ) -> SEOUrlInspectionModel | None:
        stmt = (
            select(SEOUrlInspectionModel)
            .where(
                SEOUrlInspectionModel.organization_id == organization_id,
                SEOUrlInspectionModel.url == url,
            )
            .order_by(SEOUrlInspectionModel.inspected_at.desc())
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_url_inspections(
        self,
        organization_id: UUID,
        *,
        site_id: UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[SEOUrlInspectionModel], int]:
        filters = [SEOUrlInspectionModel.organization_id == organization_id]
        if site_id is not None:
            filters.append(SEOUrlInspectionModel.site_id == site_id)
        count_stmt = select(func.count(SEOUrlInspectionModel.id)).where(*filters)
        total = (await self.session.execute(count_stmt)).scalar() or 0
        stmt = (
            select(SEOUrlInspectionModel)
            .where(*filters)
            .order_by(SEOUrlInspectionModel.inspected_at.desc())
            .limit(limit)
            .offset(offset)
        )
        rows = (await self.session.execute(stmt)).scalars().all()
        return list(rows), total
