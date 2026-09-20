"""Internal link graph analysis for SEO crawls."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from omnexa.domains.seo.parser import PageRecord


@dataclass
class LinkGraphSummary:
    total_internal_links: int = 0
    total_external_links: int = 0
    orphan_pages: list[str] = field(default_factory=list)
    broken_internal_links: list[dict[str, Any]] = field(default_factory=list)
    redirect_internal_links: list[dict[str, Any]] = field(default_factory=list)
    depth_distribution: dict[int, int] = field(default_factory=dict)
    top_inlinked_pages: list[dict[str, Any]] = field(default_factory=list)


class LinkGraphAnalyzer:
    """Analyzes topology, internal link equity, orphans, and broken links across crawled pages."""

    def __init__(self, pages: list[PageRecord]) -> None:
        self.pages = pages
        self.page_by_url: dict[str, PageRecord] = {p.url: p for p in pages}
        # Also map final URLs
        self.page_by_final_url: dict[str, PageRecord] = {p.final_url: p for p in pages}

    def analyze(self) -> LinkGraphSummary:
        inlinks_map: dict[str, list[dict[str, str]]] = {p.url: [] for p in self.pages}
        broken_links: list[dict[str, Any]] = []
        redirect_links: list[dict[str, Any]] = []
        total_internal = 0
        total_external = 0
        depth_dist: dict[int, int] = {}

        for page in self.pages:
            depth_dist[page.depth] = depth_dist.get(page.depth, 0) + 1
            total_external += len(page.links_out_external)

            for link in page.links_out_internal:
                total_internal += 1
                target = link.target_url

                # Track inlinks
                if target in inlinks_map:
                    inlinks_map[target].append({'source': page.url, 'anchor': link.anchor_text})
                elif target.rstrip('/') in inlinks_map:
                    inlinks_map[target.rstrip('/')].append(
                        {
                            'source': page.url,
                            'anchor': link.anchor_text,
                        }
                    )

                # Check if target is a known page with 4xx/5xx or crawl error
                target_page = self.page_by_url.get(target) or self.page_by_url.get(
                    target.rstrip('/')
                )
                if target_page:
                    if target_page.status_code >= 400 or target_page.crawl_error:
                        broken_links.append(
                            {
                                'source_url': page.url,
                                'target_url': target,
                                'anchor_text': link.anchor_text,
                                'status_code': target_page.status_code,
                                'error': target_page.crawl_error,
                            }
                        )
                    elif target_page.status_code in (301, 302, 303, 307, 308) or (
                        target_page.final_url
                        and target_page.final_url.rstrip('/') != target.rstrip('/')
                    ):
                        redirect_links.append(
                            {
                                'source_url': page.url,
                                'target_url': target,
                                'final_url': target_page.final_url,
                                'status_code': target_page.status_code,
                            }
                        )

        # Update inlinks_count on PageRecord objects
        for page in self.pages:
            in_list = inlinks_map.get(page.url, [])
            if not in_list and page.url.rstrip('/') in inlinks_map:
                in_list = inlinks_map.get(page.url.rstrip('/'), [])
            page.inlinks_count = len(in_list)

        # Identify orphan pages: depth > 0 or sitemap/discovered pages with 0 internal inlinks
        orphan_pages: list[str] = []
        for page in self.pages:
            # Seed pages at depth 0 are usually entry points, but if discovered via sitemap or depth > 0 with 0 inlinks, they are orphans
            if page.inlinks_count == 0 and page.discovery_source in ('sitemap', 'inlink', 'orphan'):
                orphan_pages.append(page.url)

        # Top inlinked pages
        sorted_by_inlinks = sorted(self.pages, key=lambda p: p.inlinks_count, reverse=True)
        top_inlinked = [
            {'url': p.url, 'inlinks_count': p.inlinks_count, 'title': p.title}
            for p in sorted_by_inlinks[:20]
        ]

        return LinkGraphSummary(
            total_internal_links=total_internal,
            total_external_links=total_external,
            orphan_pages=orphan_pages,
            broken_internal_links=broken_links,
            redirect_internal_links=redirect_links,
            depth_distribution=depth_dist,
            top_inlinked_pages=top_inlinked,
        )
