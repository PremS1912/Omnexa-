"""SEO domain package."""

from omnexa.domains.seo.models import (
    SEOCrawlModel,
    SEOIssueModel,
    SEOLinkModel,
    SEOMetricObservationModel,
    SEOPageModel,
    SEOSiteConnectionModel,
    SEOUrlInspectionModel,
)

__all__ = [
    'SEOCrawlModel',
    'SEOPageModel',
    'SEOLinkModel',
    'SEOIssueModel',
    'SEOSiteConnectionModel',
    'SEOMetricObservationModel',
    'SEOUrlInspectionModel',
]
