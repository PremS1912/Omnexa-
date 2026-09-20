"""Declarative SEO rule engine and technical audit issue analyzer."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlparse

from omnexa.domains.seo.graph import LinkGraphSummary
from omnexa.domains.seo.parser import PageRecord

RULE_SET_VERSION = '1.0.0'

# Severity scoring weights (deductions from 100)
SEVERITY_DEDUCTIONS = {
    'critical': 15.0,
    'high': 8.0,
    'medium': 4.0,
    'low': 1.0,
    'info': 0.0,
}


@dataclass
class RuleDefinition:
    rule_id: str
    category: str
    severity: str
    title: str
    description: str
    recommendation: str


@dataclass
class DetectedIssue:
    rule_id: str
    category: str
    severity: str
    title: str
    message: str
    url: str
    evidence: dict[str, Any] = field(default_factory=dict)
    recommendation: str = ''
    page_id: str | None = None


RULES_CATALOG: dict[str, RuleDefinition] = {
    # Indexability
    'INDEX_BLOCKED_ROBOTS': RuleDefinition(
        rule_id='INDEX_BLOCKED_ROBOTS',
        category='indexability',
        severity='high',
        title='Page Blocked by robots.txt',
        description='Search engine crawlers are explicitly disallowed from crawling this page.',
        recommendation='Update robots.txt directives if this page should be indexed by search engines.',
    ),
    'INDEX_NOINDEX_DIRECTIVE': RuleDefinition(
        rule_id='INDEX_NOINDEX_DIRECTIVE',
        category='indexability',
        severity='medium',
        title='Noindex Directive Present',
        description='The page contains a noindex meta tag or X-Robots-Tag header.',
        recommendation='Remove the noindex tag if this page is intended to rank in organic search results.',
    ),
    'INDEX_CANONICAL_MISMATCH': RuleDefinition(
        rule_id='INDEX_CANONICAL_MISMATCH',
        category='indexability',
        severity='medium',
        title='Canonical Tag Points to Different URL',
        description='The canonical link element specifies a different target URL.',
        recommendation='Verify that canonicalization targets the authoritative URL version.',
    ),
    # Response
    'RESP_CLIENT_ERROR_4XX': RuleDefinition(
        rule_id='RESP_CLIENT_ERROR_4XX',
        category='response',
        severity='critical',
        title='Client Error (4xx Status Code)',
        description='The server responded with a 4xx client error (e.g. 404 Not Found).',
        recommendation='Fix broken links, restore the missing resource, or set up a 301 redirect.',
    ),
    'RESP_SERVER_ERROR_5XX': RuleDefinition(
        rule_id='RESP_SERVER_ERROR_5XX',
        category='response',
        severity='critical',
        title='Server Error (5xx Status Code)',
        description='The server responded with a 5xx internal error.',
        recommendation='Investigate application server logs and database availability.',
    ),
    'RESP_REDIRECT_CHAIN': RuleDefinition(
        rule_id='RESP_REDIRECT_CHAIN',
        category='response',
        severity='medium',
        title='Redirect Chain Detected',
        description='The URL underwent multiple consecutive redirects.',
        recommendation='Update internal links to point directly to the final destination URL.',
    ),
    'RESP_REDIRECT_LOOP': RuleDefinition(
        rule_id='RESP_REDIRECT_LOOP',
        category='response',
        severity='critical',
        title='Redirect Loop Detected',
        description='The URL triggered a circular redirect chain that cannot terminate.',
        recommendation='Break the redirect loop by routing directly to the intended destination URL.',
    ),
    'RESP_SLOW_RESPONSE': RuleDefinition(
        rule_id='RESP_SLOW_RESPONSE',
        category='response',
        severity='medium',
        title='Slow Server Response Time (>1000ms)',
        description='The initial server response time exceeded 1000 milliseconds.',
        recommendation='Optimize server-side rendering, implement caching, or leverage a CDN.',
    ),
    # Metadata
    'META_TITLE_MISSING': RuleDefinition(
        rule_id='META_TITLE_MISSING',
        category='metadata',
        severity='critical',
        title='Missing Page Title Tag',
        description='The page is missing an HTML <title> tag.',
        recommendation='Add a unique, descriptive <title> tag between 10 and 60 characters.',
    ),
    'META_TITLE_TOO_LONG': RuleDefinition(
        rule_id='META_TITLE_TOO_LONG',
        category='metadata',
        severity='low',
        title='Page Title Exceeds 60 Characters',
        description='The title tag exceeds 60 characters.',
        recommendation='Shorten the title tag to keep primary keywords within 50-60 characters.',
    ),
    'META_TITLE_TOO_SHORT': RuleDefinition(
        rule_id='META_TITLE_TOO_SHORT',
        category='metadata',
        severity='low',
        title='Page Title Too Short',
        description='The title tag contains fewer than 10 characters.',
        recommendation='Expand the title tag with descriptive keywords relevant to page content.',
    ),
    'META_DESC_MISSING': RuleDefinition(
        rule_id='META_DESC_MISSING',
        category='metadata',
        severity='high',
        title='Missing Meta Description',
        description='The page lacks a meta description tag.',
        recommendation='Add a concise, compelling meta description between 70 and 160 characters.',
    ),
    'META_DESC_TOO_LONG': RuleDefinition(
        rule_id='META_DESC_TOO_LONG',
        category='metadata',
        severity='low',
        title='Meta Description Exceeds 160 Characters',
        description='The meta description tag exceeds 160 characters.',
        recommendation='Keep the meta description summary under 160 characters.',
    ),
    'META_DUPLICATE_TITLE': RuleDefinition(
        rule_id='META_DUPLICATE_TITLE',
        category='metadata',
        severity='high',
        title='Duplicate Title Tag Across Pages',
        description='Multiple pages share an identical <title> tag.',
        recommendation='Ensure each indexable URL has a distinct, tailored title tag.',
    ),
    'META_DUPLICATE_DESC': RuleDefinition(
        rule_id='META_DUPLICATE_DESC',
        category='metadata',
        severity='medium',
        title='Duplicate Meta Description Across Pages',
        description='Multiple pages share the same meta description.',
        recommendation='Provide unique meta descriptions tailored to each specific page content.',
    ),
    # Headings
    'HEAD_H1_MISSING': RuleDefinition(
        rule_id='HEAD_H1_MISSING',
        category='headings',
        severity='high',
        title='Missing H1 Heading',
        description='The page does not contain a primary <h1> heading tag.',
        recommendation='Add a single descriptive <h1> heading.',
    ),
    'HEAD_H1_MULTIPLE': RuleDefinition(
        rule_id='HEAD_H1_MULTIPLE',
        category='headings',
        severity='medium',
        title='Multiple H1 Headings',
        description='The page contains more than one <h1> heading element.',
        recommendation='Consolidate into one main <h1> heading and use <h2> for subsections.',
    ),
    'HEAD_LEVELS_SKIPPED': RuleDefinition(
        rule_id='HEAD_LEVELS_SKIPPED',
        category='headings',
        severity='low',
        title='Skipped Heading Hierarchy Levels',
        description='Headings skip numerical order (e.g. <h1> followed directly by <h3>).',
        recommendation='Maintain a clean hierarchical heading structure without skipping levels.',
    ),
    # Content
    'CONTENT_THIN': RuleDefinition(
        rule_id='CONTENT_THIN',
        category='content',
        severity='high',
        title='Thin Word-Count Content',
        description='The page contains fewer than 200 words of visible text.',
        recommendation='Expand content with valuable, comprehensive information matching user intent.',
    ),
    'CONTENT_DUPLICATE_HASH': RuleDefinition(
        rule_id='CONTENT_DUPLICATE_HASH',
        category='content',
        severity='high',
        title='Duplicate Content Cluster',
        description='The exact same body text appears on multiple distinct URLs.',
        recommendation='Consolidate duplicate pages via 301 redirect or canonicalization.',
    ),
    # Links
    'LINK_BROKEN_INTERNAL': RuleDefinition(
        rule_id='LINK_BROKEN_INTERNAL',
        category='links',
        severity='critical',
        title='Broken Internal Link',
        description='An internal link points to a destination returning a 4xx or 5xx status code.',
        recommendation='Update the anchor tag href attribute to point to a working URL.',
    ),
    'LINK_ORPHAN_PAGE': RuleDefinition(
        rule_id='LINK_ORPHAN_PAGE',
        category='links',
        severity='medium',
        title='Orphan Page (No Internal Inlinks)',
        description='This page was discovered but has zero internal inlinks.',
        recommendation='Link to this page from relevant parent or sibling navigation sections.',
    ),
    'LINK_REDIRECT_INTERNAL': RuleDefinition(
        rule_id='LINK_REDIRECT_INTERNAL',
        category='links',
        severity='low',
        title='Internal Link Points to Redirect',
        description='An internal link points to a URL that redirects.',
        recommendation='Update internal links to reference the final 200 OK target URL directly.',
    ),
    'LINK_EXCESSIVE_OUTLINKS': RuleDefinition(
        rule_id='LINK_EXCESSIVE_OUTLINKS',
        category='links',
        severity='low',
        title='Excessive Outgoing Links',
        description='The page contains more than 200 outgoing links.',
        recommendation='Curate navigation links to focus crawl priority on high-value pages.',
    ),
    # Images
    'IMG_MISSING_ALT': RuleDefinition(
        rule_id='IMG_MISSING_ALT',
        category='images',
        severity='medium',
        title='Image Missing Alt Attribute',
        description='One or more images lack descriptive alt text.',
        recommendation='Add descriptive alt attributes to all content-bearing images.',
    ),
    # Structured data
    'SCHEMA_JSONLD_INVALID': RuleDefinition(
        rule_id='SCHEMA_JSONLD_INVALID',
        category='structured_data',
        severity='medium',
        title='Invalid JSON-LD Syntax',
        description='The page contains malformed JSON-LD structured data.',
        recommendation='Validate JSON-LD against Schema.org specifications using JSON validators.',
    ),
    # Internationalisation
    'I18N_HREFLANG_MISSING_RETURN': RuleDefinition(
        rule_id='I18N_HREFLANG_MISSING_RETURN',
        category='internationalisation',
        severity='medium',
        title='Missing Hreflang Return Tag',
        description='An alternate language tag was declared without reciprocal return tagging.',
        recommendation='Ensure all alternate language URLs declare bi-directional hreflang links.',
    ),
    # URL Structure
    'URL_EXCESSIVE_PARAMS': RuleDefinition(
        rule_id='URL_EXCESSIVE_PARAMS',
        category='url_structure',
        severity='low',
        title='Excessive URL Query Parameters',
        description='The URL contains more than 3 query parameters.',
        recommendation='Use clean path-based routing or canonicalize parameterized variations.',
    ),
    'URL_UPPERCASE_CHARACTERS': RuleDefinition(
        rule_id='URL_UPPERCASE_CHARACTERS',
        category='url_structure',
        severity='low',
        title='Uppercase Characters in URL Path',
        description='The URL path contains uppercase characters.',
        recommendation='Standardize all URL paths to lowercase.',
    ),
}


class SEORuleEngine:
    """Evaluates declarative rules over PageRecords and link graph."""

    def __init__(self, rule_catalog: dict[str, RuleDefinition] | None = None) -> None:
        self.catalog = rule_catalog or RULES_CATALOG

    def _create_issue(
        self,
        rule_id: str,
        url: str,
        evidence: dict[str, Any],
        custom_message: str | None = None,
    ) -> DetectedIssue | None:
        defn = self.catalog.get(rule_id)
        if not defn:
            return None
        return DetectedIssue(
            rule_id=defn.rule_id,
            category=defn.category,
            severity=defn.severity,
            title=defn.title,
            message=custom_message or defn.description,
            url=url,
            evidence=evidence,
            recommendation=defn.recommendation,
        )

    def evaluate(
        self,
        pages: list[PageRecord],
        graph_summary: LinkGraphSummary | None = None,
    ) -> tuple[list[DetectedIssue], float, dict[str, float], dict[str, Any]]:
        """Run full declarative evaluation and compute scores and summary."""
        issues: list[DetectedIssue] = []

        # 1. Per-page rules
        for page in pages:
            page_issues = self._evaluate_page(page)
            issues.extend(page_issues)

        # 2. Cross-page duplicate detection
        cross_issues = self._evaluate_cross_page(pages)
        issues.extend(cross_issues)

        # 3. Link graph issues
        if graph_summary:
            graph_issues = self._evaluate_graph(graph_summary)
            issues.extend(graph_issues)

        # 4. Calculate technical SEO score and category scores
        seo_score, category_scores, summary = self._calculate_scores_and_summary(pages, issues)

        return issues, seo_score, category_scores, summary

    def _evaluate_page(self, page: PageRecord) -> list[DetectedIssue]:
        issues: list[DetectedIssue] = []

        # Indexability rules
        if page.indexability_reason == 'blocked_by_robots':
            iss = self._create_issue(
                'INDEX_BLOCKED_ROBOTS',
                page.url,
                {'reason': 'blocked_by_robots', 'url': page.url},
            )
            if iss:
                issues.append(iss)

        if page.indexability_reason in ('noindex_meta', 'noindex_header'):
            iss = self._create_issue(
                'INDEX_NOINDEX_DIRECTIVE',
                page.url,
                {'meta_robots': page.meta_robots, 'x_robots_tag': page.x_robots_tag},
            )
            if iss:
                issues.append(iss)

        if not page.canonical_resolved and page.canonical_url:
            iss = self._create_issue(
                'INDEX_CANONICAL_MISMATCH',
                page.url,
                {'declared_canonical': page.canonical_url, 'actual_url': page.final_url},
            )
            if iss:
                issues.append(iss)

        # Response rules
        if 400 <= page.status_code < 500:
            iss = self._create_issue(
                'RESP_CLIENT_ERROR_4XX',
                page.url,
                {'status_code': page.status_code, 'crawl_error': page.crawl_error},
            )
            if iss:
                issues.append(iss)
        elif page.status_code >= 500:
            iss = self._create_issue(
                'RESP_SERVER_ERROR_5XX',
                page.url,
                {'status_code': page.status_code, 'crawl_error': page.crawl_error},
            )
            if iss:
                issues.append(iss)

        if len(page.redirect_chain) > 1:
            iss = self._create_issue(
                'RESP_REDIRECT_CHAIN',
                page.url,
                {
                    'redirect_hops': [
                        {'url': h.url, 'status': h.status_code} for h in page.redirect_chain
                    ],
                    'hop_count': len(page.redirect_chain),
                },
            )
            if iss:
                issues.append(iss)

        if page.crawl_error and 'loop' in page.crawl_error.lower():
            iss = self._create_issue(
                'RESP_REDIRECT_LOOP',
                page.url,
                {'error': page.crawl_error, 'final_url': page.final_url},
            )
            if iss:
                issues.append(iss)

        if page.response_time_ms > 2000 and page.status_code == 200:
            iss = self._create_issue(
                'RESP_SLOW_RESPONSE',
                page.url,
                {'response_time_ms': page.response_time_ms, 'threshold_ms': 2000},
            )
            if iss:
                issues.append(iss)
        # Content & metadata rules for 200 OK pages
        if page.status_code == 200:
            if not page.title or not page.title.strip():
                iss = self._create_issue('META_TITLE_MISSING', page.url, {'title': None})
                if iss:
                    issues.append(iss)
            elif page.title_length > 60:
                iss = self._create_issue(
                    'META_TITLE_TOO_LONG',
                    page.url,
                    {'title': page.title, 'length': page.title_length, 'max': 60},
                )
                if iss:
                    issues.append(iss)
            elif 0 < page.title_length < 10:
                iss = self._create_issue(
                    'META_TITLE_TOO_SHORT',
                    page.url,
                    {'title': page.title, 'length': page.title_length, 'min': 10},
                )
                if iss:
                    issues.append(iss)

            if not page.meta_description or not page.meta_description.strip():
                iss = self._create_issue('META_DESC_MISSING', page.url, {'meta_description': None})
                if iss:
                    issues.append(iss)
            elif page.meta_description_length > 160:
                iss = self._create_issue(
                    'META_DESC_TOO_LONG',
                    page.url,
                    {
                        'meta_description': page.meta_description,
                        'length': page.meta_description_length,
                        'max': 160,
                    },
                )
                if iss:
                    issues.append(iss)

            if page.h1_count == 0:
                iss = self._create_issue('HEAD_H1_MISSING', page.url, {'h1_count': 0})
                if iss:
                    issues.append(iss)
            elif page.h1_count > 1:
                iss = self._create_issue(
                    'HEAD_H1_MULTIPLE',
                    page.url,
                    {
                        'h1_count': page.h1_count,
                        'h1_headings': [h.text for h in page.headings if h.level == 1],
                    },
                )
                if iss:
                    issues.append(iss)

            if page.headings_skipped_levels:
                iss = self._create_issue(
                    'HEAD_LEVELS_SKIPPED',
                    page.url,
                    {'headings': [{'level': h.level, 'text': h.text} for h in page.headings]},
                )
                if iss:
                    issues.append(iss)

            if 0 < page.word_count < 200:
                iss = self._create_issue(
                    'CONTENT_THIN',
                    page.url,
                    {'word_count': page.word_count, 'min_threshold': 200},
                )
                if iss:
                    issues.append(iss)

            if page.images_missing_alt_count > 0:
                iss = self._create_issue(
                    'IMG_MISSING_ALT',
                    page.url,
                    {
                        'missing_alt_count': page.images_missing_alt_count,
                        'total_images': len(page.images),
                    },
                )
                if iss:
                    issues.append(iss)

            if not page.structured_data_valid:
                iss = self._create_issue(
                    'SCHEMA_JSONLD_INVALID',
                    page.url,
                    {'structured_data_types': page.structured_data_types},
                )
                if iss:
                    issues.append(iss)

            total_out = len(page.links_out_internal) + len(page.links_out_external)
            if total_out > 200:
                iss = self._create_issue(
                    'LINK_EXCESSIVE_OUTLINKS',
                    page.url,
                    {'total_outlinks': total_out, 'max_recommended': 200},
                )
                if iss:
                    issues.append(iss)

            parsed_u = urlparse(page.url)
            params = parse_qs(parsed_u.query)
            if len(params) > 3:
                iss = self._create_issue(
                    'URL_EXCESSIVE_PARAMS',
                    page.url,
                    {'param_count': len(params), 'params': list(params.keys())},
                )
                if iss:
                    issues.append(iss)

            if any(c.isupper() for c in parsed_u.path):
                iss = self._create_issue(
                    'URL_UPPERCASE_CHARACTERS',
                    page.url,
                    {'path': parsed_u.path},
                )
                if iss:
                    issues.append(iss)

        return issues

    def _evaluate_cross_page(self, pages: list[PageRecord]) -> list[DetectedIssue]:
        issues: list[DetectedIssue] = []
        titles_map: dict[str, list[str]] = defaultdict(list)
        desc_map: dict[str, list[str]] = defaultdict(list)
        content_hash_map: dict[str, list[str]] = defaultdict(list)

        for page in pages:
            if page.status_code == 200 and page.is_indexable:
                if page.title and page.title.strip():
                    titles_map[page.title.strip().lower()].append(page.url)
                if page.meta_description and page.meta_description.strip():
                    desc_map[page.meta_description.strip().lower()].append(page.url)
                if page.content_hash and page.word_count >= 50:
                    content_hash_map[page.content_hash].append(page.url)

        # Duplicate titles
        for title_str, urls in titles_map.items():
            if len(urls) > 1:
                for u in urls:
                    iss = self._create_issue(
                        'META_DUPLICATE_TITLE',
                        u,
                        {'duplicate_title': title_str, 'duplicate_urls': urls},
                    )
                    if iss:
                        issues.append(iss)

        # Duplicate descriptions
        for desc_str, urls in desc_map.items():
            if len(urls) > 1:
                for u in urls:
                    iss = self._create_issue(
                        'META_DUPLICATE_DESC',
                        u,
                        {'duplicate_description': desc_str, 'duplicate_urls': urls},
                    )
                    if iss:
                        issues.append(iss)

        # Duplicate content
        for chash, urls in content_hash_map.items():
            if len(urls) > 1:
                for u in urls:
                    iss = self._create_issue(
                        'CONTENT_DUPLICATE_HASH',
                        u,
                        {'content_hash': chash, 'duplicate_urls': urls},
                    )
                    if iss:
                        issues.append(iss)

        # Hreflang reciprocal return checking
        all_pages_map: dict[str, PageRecord] = {p.url.rstrip('/'): p for p in pages}
        hreflang_map: dict[str, set[str]] = {}
        for p in pages:
            hreflang_map[p.url.rstrip('/')] = {
                h['href'].rstrip('/') for h in p.hreflang_tags if 'href' in h and h['href']
            }

        for source_url, target_urls in hreflang_map.items():
            for target_url in target_urls:
                if target_url in all_pages_map and target_url != source_url:
                    target_return_tags = hreflang_map.get(target_url, set())
                    if source_url not in target_return_tags:
                        iss = self._create_issue(
                            'I18N_HREFLANG_MISSING_RETURN',
                            source_url,
                            {'source_url': source_url, 'target_url': target_url},
                            custom_message=f'Target hreflang page {target_url} does not have reciprocal hreflang return tag to {source_url}',
                        )
                        if iss:
                            issues.append(iss)

        return issues

    def _evaluate_graph(self, graph_summary: LinkGraphSummary) -> list[DetectedIssue]:
        issues: list[DetectedIssue] = []

        for bl in graph_summary.broken_internal_links:
            iss = self._create_issue(
                'LINK_BROKEN_INTERNAL',
                bl['source_url'],
                bl,
                custom_message=f'Broken internal link to {bl["target_url"]} (HTTP {bl.get("status_code")})',
            )
            if iss:
                issues.append(iss)

        for orphan_url in graph_summary.orphan_pages:
            iss = self._create_issue(
                'LINK_ORPHAN_PAGE',
                orphan_url,
                {'url': orphan_url, 'inlinks_count': 0},
            )
            if iss:
                issues.append(iss)

        for rl in graph_summary.redirect_internal_links:
            iss = self._create_issue(
                'LINK_REDIRECT_INTERNAL',
                rl['source_url'],
                rl,
                custom_message=f'Internal link points to redirect URL {rl["target_url"]} -> {rl.get("final_url")}',
            )
            if iss:
                issues.append(iss)

        return issues

    def _calculate_scores_and_summary(
        self,
        pages: list[PageRecord],
        issues: list[DetectedIssue],
    ) -> tuple[float, dict[str, float], dict[str, Any]]:
        page_count = max(1, len(pages))
        severity_counts: dict[str, int] = defaultdict(int)
        category_counts: dict[str, int] = defaultdict(int)
        category_deductions: dict[str, float] = defaultdict(float)

        total_deduction = 0.0
        for iss in issues:
            severity_counts[iss.severity] += 1
            category_counts[iss.category] += 1
            weight = SEVERITY_DEDUCTIONS.get(iss.severity, 0.0)
            # Scale deduction by number of pages to avoid 1 issue in 100 pages dropping score to 0
            scaled_deduction = weight / (1.0 + (page_count * 0.1))
            total_deduction += scaled_deduction
            category_deductions[iss.category] += scaled_deduction

        overall_score = max(0.0, min(100.0, round(100.0 - total_deduction, 1)))

        categories = [
            'indexability',
            'response',
            'metadata',
            'headings',
            'content',
            'links',
            'images',
            'structured_data',
            'internationalisation',
            'url_structure',
        ]
        category_scores: dict[str, float] = {}
        for cat in categories:
            cat_ded = category_deductions.get(cat, 0.0)
            category_scores[cat] = max(0.0, min(100.0, round(100.0 - cat_ded * 2.0, 1)))

        status_counts: dict[str, int] = defaultdict(int)
        for p in pages:
            status_bucket = f'{p.status_code // 100}xx' if p.status_code >= 100 else 'error'
            status_counts[status_bucket] += 1

        summary = {
            'total_pages': len(pages),
            'total_issues': len(issues),
            'severity_counts': dict(severity_counts),
            'category_counts': dict(category_counts),
            'status_counts': dict(status_counts),
            'indexable_pages': sum(1 for p in pages if p.is_indexable),
            'non_indexable_pages': sum(1 for p in pages if not p.is_indexable),
        }

        return overall_score, category_scores, summary
