"""Crawler engine and frontier orchestration for SEO analysis."""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from omnexa.domains.seo.client import FetchResult, SafeCrawlerClient
from omnexa.domains.seo.graph import LinkGraphAnalyzer, LinkGraphSummary
from omnexa.domains.seo.parser import LinkRecord, PageRecord, parse_page_record
from omnexa.domains.seo.robots import RobotsTxtParser, SitemapParser
from omnexa.domains.seo.rules import DetectedIssue, SEORuleEngine


@dataclass
class FrontierItem:
    url: str
    depth: int
    discovery_source: str


@dataclass
class CrawlResult:
    pages: list[PageRecord]
    links: list[LinkRecord]
    issues: list[DetectedIssue]
    graph_summary: LinkGraphSummary
    seo_score: float
    category_scores: dict[str, float]
    summary: dict[str, Any]
    total_urls_found: int
    total_urls_crawled: int
    status: str = 'completed'
    error_message: str | None = None


class SEOCrawler:
    """Polite, scoped, and SSRF-safe technical crawler."""

    def __init__(
        self,
        target_domain: str,
        seed_urls: list[str],
        *,
        allowed_domains: list[str] | None = None,
        max_pages: int = 100,
        max_depth: int = 5,
        crawl_delay_ms: int = 100,
        max_concurrency: int = 4,
        user_agent: str | None = None,
        include_subdomains: bool = True,
        exclude_patterns: list[str] | None = None,
        fetch_sitemaps: bool = True,
        respect_robots: bool = True,
        client: SafeCrawlerClient | None = None,
    ) -> None:
        self.target_domain = target_domain.lower().lstrip('.')
        self.seed_urls = seed_urls
        self.max_pages = min(max(1, max_pages), 1000)
        self.max_depth = min(max(0, max_depth), 20)
        self.crawl_delay = max(0, crawl_delay_ms) / 1000.0
        self.max_concurrency = min(max(1, max_concurrency), 10)
        self.include_subdomains = include_subdomains
        self.exclude_patterns = exclude_patterns or []
        self.fetch_sitemaps = fetch_sitemaps
        self.respect_robots = respect_robots

        domains = set(allowed_domains) if allowed_domains else {self.target_domain}
        domains.add(self.target_domain)
        self.allowed_domains = {d.lower().lstrip('.') for d in domains}

        self.client = client or SafeCrawlerClient(
            user_agent=user_agent or 'OmnexaBot/1.0 (+https://omnexa.ai/bot; bot@omnexa.ai)',
            allowed_domains=self.allowed_domains,
        )

        self.robots_parser = RobotsTxtParser()
        self.rule_engine = SEORuleEngine()
        self.visited_urls: set[str] = set()
        self.queued_urls: set[str] = set()
        self.page_records: list[PageRecord] = []
        self.all_links: list[LinkRecord] = []

    def _is_url_in_scope(self, url: str) -> bool:
        try:
            parsed = urlparse(url)
        except Exception:
            return False

        if parsed.scheme not in ('http', 'https'):
            return False

        host = (parsed.hostname or '').lower()
        if not host:
            return False

        matched = False
        for allowed in self.allowed_domains:
            if host == allowed:
                matched = True
                break
            if self.include_subdomains and host.endswith('.' + allowed):
                matched = True
                break
        if not matched:
            return False

        path = parsed.path or '/'
        for pattern in self.exclude_patterns:
            if pattern and re.search(pattern, path):
                return False

        return True

    async def _init_robots_and_sitemaps(self, frontier: list[FrontierItem]) -> None:
        """Fetch robots.txt and sitemaps to seed the frontier."""
        primary_scheme = 'https'
        if self.seed_urls:
            parsed_seed = urlparse(self.seed_urls[0])
            if parsed_seed.scheme:
                primary_scheme = parsed_seed.scheme

        robots_url = f'{primary_scheme}://{self.target_domain}/robots.txt'
        if self.respect_robots:
            fetch_res = await self.client.fetch(robots_url)
            if fetch_res.status_code == 200 and fetch_res.body:
                self.robots_parser.parse(fetch_res.body)
                custom_delay = self.robots_parser.get_crawl_delay(self.client.user_agent)
                if custom_delay is not None:
                    self.crawl_delay = max(self.crawl_delay, custom_delay)

        if self.fetch_sitemaps:
            sitemap_queue = list(self.robots_parser.sitemaps)
            if not sitemap_queue:
                sitemap_queue.append(f'{primary_scheme}://{self.target_domain}/sitemap.xml')

            visited_sitemaps: set[str] = set()
            max_sitemaps = 10
            max_sitemap_urls = self.max_pages * 5

            while (
                sitemap_queue
                and len(visited_sitemaps) < max_sitemaps
                and len(frontier) < max_sitemap_urls
            ):
                sm_url = sitemap_queue.pop(0)
                if sm_url in visited_sitemaps or not self._is_url_in_scope(sm_url):
                    continue
                visited_sitemaps.add(sm_url)

                try:
                    sm_res = await self.client.fetch(sm_url)
                    if sm_res.status_code == 200 and sm_res.body:
                        discovered_urls, sub_sitemaps = SitemapParser.parse(sm_res.body)
                        for u in discovered_urls:
                            clean_u = u.split('#')[0].strip()
                            if (
                                clean_u
                                and self._is_url_in_scope(clean_u)
                                and clean_u not in self.queued_urls
                                and len(frontier) < max_sitemap_urls
                            ):
                                self.queued_urls.add(clean_u)
                                frontier.append(
                                    FrontierItem(url=clean_u, depth=1, discovery_source='sitemap')
                                )
                        for sub_sm in sub_sitemaps:
                            clean_sub = sub_sm.split('#')[0].strip()
                            if (
                                clean_sub
                                and clean_sub not in visited_sitemaps
                                and clean_sub not in sitemap_queue
                                and self._is_url_in_scope(clean_sub)
                            ):
                                sitemap_queue.append(clean_sub)
                except Exception:
                    pass

    async def crawl(self, cancel_event: asyncio.Event | None = None) -> CrawlResult:
        frontier: list[FrontierItem] = []

        # Seed URLs first
        for seed in self.seed_urls:
            clean_seed = seed.split('#')[0].strip()
            if (
                clean_seed
                and self._is_url_in_scope(clean_seed)
                and clean_seed not in self.queued_urls
            ):
                self.queued_urls.add(clean_seed)
                frontier.append(FrontierItem(url=clean_seed, depth=0, discovery_source='seed'))

        # Fetch robots.txt and discover sitemaps
        try:
            await self._init_robots_and_sitemaps(frontier)
        except Exception:
            pass

        semaphore = asyncio.Semaphore(self.max_concurrency)
        total_found = len(self.queued_urls)
        status = 'completed'
        error_message = None

        while frontier and len(self.visited_urls) < self.max_pages:
            if cancel_event and cancel_event.is_set():
                status = 'cancelled'
                break

            batch = frontier[: self.max_concurrency]
            frontier = frontier[self.max_concurrency :]

            tasks = [self._process_item(item, semaphore) for item in batch]
            results = await asyncio.gather(*tasks, return_exceptions=True)

            for res in results:
                if isinstance(res, BaseException) or res is None:
                    continue

                page_record, new_frontier_items = res
                self.page_records.append(page_record)
                self.all_links.extend(page_record.links_out_internal)
                self.all_links.extend(page_record.links_out_external)

                for n_item in new_frontier_items:
                    if len(self.queued_urls) < self.max_pages * 5:
                        self.queued_urls.add(n_item.url)
                        frontier.append(n_item)
                        total_found += 1

            if self.crawl_delay > 0:
                await asyncio.sleep(self.crawl_delay)

        # Post-crawl analysis
        graph_analyzer = LinkGraphAnalyzer(self.page_records)
        graph_summary = graph_analyzer.analyze()

        issues, seo_score, category_scores, summary = self.rule_engine.evaluate(
            self.page_records, graph_summary
        )

        return CrawlResult(
            pages=self.page_records,
            links=self.all_links,
            issues=issues,
            graph_summary=graph_summary,
            seo_score=seo_score,
            category_scores=category_scores,
            summary=summary,
            total_urls_found=total_found,
            total_urls_crawled=len(self.page_records),
            status=status,
            error_message=error_message,
        )

    async def _process_item(
        self,
        item: FrontierItem,
        semaphore: asyncio.Semaphore,
    ) -> tuple[PageRecord, list[FrontierItem]] | None:
        if item.url in self.visited_urls:
            return None
        self.visited_urls.add(item.url)

        async with semaphore:
            # Check robots.txt permissions
            robots_blocked = False
            if self.respect_robots and not self.robots_parser.is_allowed(
                self.client.user_agent, item.url
            ):
                robots_blocked = True

            if robots_blocked:
                rec = parse_page_record(
                    FetchResult(url=item.url, final_url=item.url, status_code=0),
                    target_domain=self.target_domain,
                    depth=item.depth,
                    discovery_source=item.discovery_source,
                    robots_blocked=True,
                )
                return rec, []

            fetch_res = await self.client.fetch(item.url)
            page_record = parse_page_record(
                fetch_res,
                target_domain=self.target_domain,
                depth=item.depth,
                discovery_source=item.discovery_source,
            )

            new_items: list[FrontierItem] = []
            if item.depth < self.max_depth:
                for link in page_record.links_out_internal:
                    target = link.target_url
                    if (
                        self._is_url_in_scope(target)
                        and target not in self.visited_urls
                        and target not in self.queued_urls
                    ):
                        self.queued_urls.add(target)
                        new_items.append(
                            FrontierItem(
                                url=target, depth=item.depth + 1, discovery_source='inlink'
                            )
                        )

            return page_record, new_items

    run = crawl
