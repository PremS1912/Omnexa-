"""SEO intelligence API routes."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.seo.deps import get_organization_id, get_seo_service
from omnexa.domains.seo.schemas import (
    CrawlComparisonResponse,
    CrawlCreateRequest,
    LinkGraphResponse,
    PaginatedResponse,
    SEOCrawlResponse,
    SEOIssueResponse,
    SEOLandingPagePerformance,
    SEOLinkResponse,
    SEOMetricObservationResponse,
    SEOPageIntelligenceResponse,
    SEOPageResponse,
    SEOQueryPerformance,
    SEOSiteCreateRequest,
    SEOSitePerformanceResponse,
    SEOSiteResponse,
    SEOSiteSyncRequest,
    SEOSiteSyncResponse,
    SEOSiteUpdateRequest,
    SEOUrlInspectionResponse,
)
from omnexa.domains.seo.service import SEOService

router = APIRouter(prefix='/seo', tags=['SEO Intelligence'])


@router.post('/crawls', response_model=SEOCrawlResponse, status_code=status.HTTP_201_CREATED)
async def create_crawl(
    payload: CrawlCreateRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[SEOService, Depends(get_seo_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> SEOCrawlResponse:
    """Trigger a new SEO website crawl and technical analysis."""
    try:
        crawl = await service.start_crawl(organization_id, payload)
        return SEOCrawlResponse.model_validate(crawl)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get('/crawls', response_model=PaginatedResponse[SEOCrawlResponse])
async def list_crawls(
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[SEOService, Depends(get_seo_service)],
    user: Annotated[User, Depends(get_current_user)],
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> PaginatedResponse[SEOCrawlResponse]:
    """List historical website crawls for the current organization."""
    crawls, total = await service.list_crawls(organization_id, limit=limit, offset=offset)
    return PaginatedResponse(
        items=[SEOCrawlResponse.model_validate(c) for c in crawls],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get('/crawls/{crawl_id}', response_model=SEOCrawlResponse)
async def get_crawl(
    crawl_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[SEOService, Depends(get_seo_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> SEOCrawlResponse:
    """Retrieve summary and status for a specific crawl."""
    crawl = await service.get_crawl(organization_id, crawl_id)
    if not crawl:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Crawl not found')
    return SEOCrawlResponse.model_validate(crawl)


@router.post('/crawls/{crawl_id}/cancel', response_model=SEOCrawlResponse)
async def cancel_crawl(
    crawl_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[SEOService, Depends(get_seo_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> SEOCrawlResponse:
    """Cancel an ongoing crawl execution."""
    crawl = await service.cancel_crawl(organization_id, crawl_id)
    if not crawl:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Crawl not found')
    return SEOCrawlResponse.model_validate(crawl)


@router.delete('/crawls/{crawl_id}', status_code=status.HTTP_204_NO_CONTENT)
async def delete_crawl(
    crawl_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[SEOService, Depends(get_seo_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> None:
    """Delete a crawl and all associated pages, links, and issues."""
    deleted = await service.delete_crawl(organization_id, crawl_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Crawl not found')


@router.get('/crawls/{crawl_id}/pages', response_model=PaginatedResponse[SEOPageResponse])
async def list_crawl_pages(
    crawl_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[SEOService, Depends(get_seo_service)],
    user: Annotated[User, Depends(get_current_user)],
    is_indexable: bool | None = Query(None),
    status_code: int | None = Query(None),
    search: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> PaginatedResponse[SEOPageResponse]:
    """List structured PageRecords discovered in a crawl."""
    pages, total = await service.list_pages(
        organization_id,
        crawl_id,
        is_indexable=is_indexable,
        status_code=status_code,
        search=search,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(
        items=[SEOPageResponse.model_validate(p) for p in pages],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get('/crawls/{crawl_id}/pages/{page_id}', response_model=SEOPageResponse)
async def get_crawl_page(
    crawl_id: UUID,
    page_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[SEOService, Depends(get_seo_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> SEOPageResponse:
    """Retrieve detailed PageRecord analysis for a single URL."""
    page = await service.get_page(organization_id, crawl_id, page_id)
    if not page:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Page record not found')
    return SEOPageResponse.model_validate(page)


@router.get('/crawls/{crawl_id}/links', response_model=PaginatedResponse[SEOLinkResponse])
async def list_crawl_links(
    crawl_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[SEOService, Depends(get_seo_service)],
    user: Annotated[User, Depends(get_current_user)],
    is_internal: bool | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> PaginatedResponse[SEOLinkResponse]:
    """List internal and external links discovered during the crawl."""
    links, total = await service.list_links(
        organization_id,
        crawl_id,
        is_internal=is_internal,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(
        items=[SEOLinkResponse.model_validate(link_item) for link_item in links],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get('/crawls/{crawl_id}/issues', response_model=PaginatedResponse[SEOIssueResponse])
async def list_crawl_issues(
    crawl_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[SEOService, Depends(get_seo_service)],
    user: Annotated[User, Depends(get_current_user)],
    severity: str | None = Query(None),
    category: str | None = Query(None),
    url: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> PaginatedResponse[SEOIssueResponse]:
    """List technical SEO issues identified by declarative rules."""
    issues, total = await service.list_issues(
        organization_id,
        crawl_id,
        severity=severity,
        category=category,
        url=url,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(
        items=[SEOIssueResponse.model_validate(iss) for iss in issues],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get('/crawls/{crawl_id}/graph', response_model=LinkGraphResponse)
async def get_crawl_graph(
    crawl_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[SEOService, Depends(get_seo_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> LinkGraphResponse:
    """Retrieve internal link graph topology, orphan pages, and depth distribution."""
    metrics = await service.get_graph_metrics(organization_id, crawl_id)
    if not metrics:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Crawl not found')
    return metrics


@router.get('/compare', response_model=CrawlComparisonResponse)
async def compare_crawls(
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[SEOService, Depends(get_seo_service)],
    user: Annotated[User, Depends(get_current_user)],
    crawl_a: UUID = Query(..., alias='crawl_a_id', description='Baseline crawl ID'),
    crawl_b: UUID = Query(..., alias='crawl_b_id', description='Newer crawl ID'),
) -> CrawlComparisonResponse:
    """Compare two crawl executions to track SEO regressions, fixes, and score changes."""
    try:
        return await service.compare_crawls(organization_id, crawl_a, crawl_b)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


# --- Site Connections & Data Sources (Phase 19) ---


@router.post('/sites', response_model=SEOSiteResponse, status_code=status.HTTP_201_CREATED)
async def create_site(
    payload: SEOSiteCreateRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[SEOService, Depends(get_seo_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> SEOSiteResponse:
    """Register and link a site domain to Search Console / GA4."""
    try:
        site = await service.create_site(organization_id, payload)
        return SEOSiteResponse.model_validate(site)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get('/sites', response_model=PaginatedResponse[SEOSiteResponse])
async def list_sites(
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[SEOService, Depends(get_seo_service)],
    user: Annotated[User, Depends(get_current_user)],
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> PaginatedResponse[SEOSiteResponse]:
    """List registered SEO site connections for this organization."""
    sites, total = await service.list_sites(organization_id, limit=limit, offset=offset)
    return PaginatedResponse(
        items=[SEOSiteResponse.model_validate(s) for s in sites],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get('/sites/{site_id}', response_model=SEOSiteResponse)
async def get_site(
    site_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[SEOService, Depends(get_seo_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> SEOSiteResponse:
    """Get details for a registered SEO site connection."""
    site = await service.get_site(organization_id, site_id)
    if not site:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Site not found')
    return SEOSiteResponse.model_validate(site)


@router.patch('/sites/{site_id}', response_model=SEOSiteResponse)
async def update_site(
    site_id: UUID,
    payload: SEOSiteUpdateRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[SEOService, Depends(get_seo_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> SEOSiteResponse:
    """Update configurations or linked connections for an SEO site."""
    updated = await service.update_site(organization_id, site_id, payload)
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Site not found')
    return SEOSiteResponse.model_validate(updated)


@router.delete('/sites/{site_id}', status_code=status.HTTP_204_NO_CONTENT)
async def delete_site(
    site_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[SEOService, Depends(get_seo_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> None:
    """Delete an SEO site connection."""
    deleted = await service.delete_site(organization_id, site_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Site not found')


@router.post('/sites/{site_id}/sync', response_model=SEOSiteSyncResponse)
async def sync_site(
    site_id: UUID,
    payload: SEOSiteSyncRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[SEOService, Depends(get_seo_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> SEOSiteSyncResponse:
    """Trigger background synchronization of Google Search Console and/or Analytics metrics."""
    try:
        return await service.sync_site(organization_id, site_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get('/sites/{site_id}/performance', response_model=SEOSitePerformanceResponse)
async def get_site_performance(
    site_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[SEOService, Depends(get_seo_service)],
    user: Annotated[User, Depends(get_current_user)],
    start_date: str | None = Query(None, description='Start date YYYY-MM-DD'),
    end_date: str | None = Query(None, description='End date YYYY-MM-DD'),
) -> SEOSitePerformanceResponse:
    """Get aggregated performance metrics and daily timeseries for a site."""
    try:
        return await service.get_site_performance(organization_id, site_id, start_date, end_date)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get('/sites/{site_id}/queries', response_model=list[SEOQueryPerformance])
async def get_site_queries(
    site_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[SEOService, Depends(get_seo_service)],
    user: Annotated[User, Depends(get_current_user)],
    start_date: str | None = Query(None),
    end_date: str | None = Query(None),
    limit: int = Query(50, ge=1, le=500),
) -> list[SEOQueryPerformance]:
    """Get top performing search queries ranked by clicks and impressions."""
    try:
        return await service.get_site_queries(
            organization_id, site_id, start_date, end_date, limit=limit
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get('/sites/{site_id}/landing-pages', response_model=list[SEOLandingPagePerformance])
async def get_site_landing_pages(
    site_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[SEOService, Depends(get_seo_service)],
    user: Annotated[User, Depends(get_current_user)],
    start_date: str | None = Query(None),
    end_date: str | None = Query(None),
    limit: int = Query(50, ge=1, le=500),
) -> list[SEOLandingPagePerformance]:
    """Get top landing pages combining organic search and analytics performance."""
    try:
        return await service.get_site_landing_pages(
            organization_id, site_id, start_date, end_date, limit=limit
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get('/sites/{site_id}/page-intelligence', response_model=SEOPageIntelligenceResponse)
async def get_page_intelligence(
    site_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[SEOService, Depends(get_seo_service)],
    user: Annotated[User, Depends(get_current_user)],
    crawl_id: UUID | None = Query(None, description='Optional specific crawl to join with'),
) -> SEOPageIntelligenceResponse:
    """Get joined intelligence cross-referencing crawler issues with live performance signals."""
    try:
        return await service.get_page_intelligence(organization_id, site_id, crawl_id=crawl_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post('/sites/{site_id}/inspect-url', response_model=SEOUrlInspectionResponse)
async def inspect_url(
    site_id: UUID,
    url: Annotated[
        str, Query(min_length=1, description='Full page URL to inspect in Search Console')
    ],
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[SEOService, Depends(get_seo_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> SEOUrlInspectionResponse:
    """Inspect index status and Google canonical for a URL live via Search Console."""
    try:
        inspection = await service.inspect_url(organization_id, site_id, url)
        return SEOUrlInspectionResponse.model_validate(inspection)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.get('/observations', response_model=PaginatedResponse[SEOMetricObservationResponse])
async def list_observations(
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[SEOService, Depends(get_seo_service)],
    user: Annotated[User, Depends(get_current_user)],
    site_id: UUID | None = Query(None),
    entity_type: str | None = Query(None),
    entity_id: str | None = Query(None),
    metric: str | None = Query(None),
    source: str | None = Query(None),
    start_date: str | None = Query(None),
    end_date: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> PaginatedResponse[SEOMetricObservationResponse]:
    """Query raw normalized metric observations across all entities, sources, and dates."""
    obs, total = await service.list_observations(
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
    return PaginatedResponse(
        items=[SEOMetricObservationResponse.model_validate(o) for o in obs],
        total=total,
        limit=limit,
        offset=offset,
    )
