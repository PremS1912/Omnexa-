"""HTML parser and PageRecord extractor for SEO technical analysis."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlparse

from omnexa.domains.seo.client import FetchResult, RedirectHop


@dataclass
class LinkRecord:
    target_url: str
    anchor_text: str
    is_internal: bool
    is_nofollow: bool = False
    link_type: str = 'hyperlink'


@dataclass
class ImageRecord:
    src: str
    alt: str
    has_alt: bool
    width: str | None = None
    height: str | None = None


@dataclass
class HeadingRecord:
    level: int
    text: str


@dataclass
class PageRecord:
    url: str
    final_url: str
    status_code: int
    depth: int = 0
    discovery_source: str = 'seed'
    is_indexable: bool = True
    indexability_reason: str = 'indexable'
    canonical_url: str | None = None
    canonical_resolved: bool = True
    title: str | None = None
    title_length: int = 0
    meta_description: str | None = None
    meta_description_length: int = 0
    meta_keywords: str | None = None
    meta_robots: str | None = None
    x_robots_tag: str | None = None
    language: str | None = None
    word_count: int = 0
    content_hash: str | None = None
    text_preview: str = ''
    response_time_ms: int = 0
    content_type: str | None = None
    content_length: int = 0
    redirect_chain: list[RedirectHop] = field(default_factory=list)
    headings: list[HeadingRecord] = field(default_factory=list)
    h1_count: int = 0
    h2_count: int = 0
    missing_h1: bool = False
    multiple_h1: bool = False
    headings_skipped_levels: bool = False
    links_out_internal: list[LinkRecord] = field(default_factory=list)
    links_out_external: list[LinkRecord] = field(default_factory=list)
    images: list[ImageRecord] = field(default_factory=list)
    images_missing_alt_count: int = 0
    structured_data_types: list[str] = field(default_factory=list)
    structured_data_valid: bool = True
    structured_data_blocks: list[dict[str, Any]] = field(default_factory=list)
    hreflang_tags: list[dict[str, str]] = field(default_factory=list)
    open_graph: dict[str, str] = field(default_factory=dict)
    twitter_cards: dict[str, str] = field(default_factory=dict)
    inlinks_count: int = 0
    crawl_error: str | None = None


class SEOHtmlParser(HTMLParser):
    """Safe streaming HTML parser that extracts technical SEO signals."""

    def __init__(self, base_url: str, target_domain: str) -> None:
        super().__init__()
        self.base_url = base_url
        self.target_domain = target_domain.lower().lstrip('.')
        self.title_parts: list[str] = []
        self.in_title = False
        self.in_script = False
        self.in_style = False
        self.in_heading = False
        self.current_heading_level = 0
        self.current_heading_parts: list[str] = []
        self.in_anchor = False
        self.current_anchor_href: str | None = None
        self.current_anchor_rel: str = ''
        self.current_anchor_parts: list[str] = []
        self.in_jsonld = False
        self.jsonld_parts: list[str] = []

        self.language: str | None = None
        self.title: str | None = None
        self.meta_description: str | None = None
        self.meta_keywords: str | None = None
        self.meta_robots: str | None = None
        self.canonical_url: str | None = None
        self.hreflang_tags: list[dict[str, str]] = []
        self.open_graph: dict[str, str] = {}
        self.twitter_cards: dict[str, str] = {}
        self.headings: list[HeadingRecord] = []
        self.internal_links: list[LinkRecord] = []
        self.external_links: list[LinkRecord] = []
        self.images: list[ImageRecord] = []
        self.jsonld_raw_blocks: list[str] = []
        self.text_tokens: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_dict = {k.lower(): (v or '').strip() for k, v in attrs}
        tag_lower = tag.lower()

        if tag_lower == 'html':
            if 'lang' in attr_dict:
                self.language = attr_dict['lang']
        elif tag_lower == 'title':
            self.in_title = True
        elif tag_lower == 'script':
            self.in_script = True
            if attr_dict.get('type', '').lower() == 'application/ld+json':
                self.in_jsonld = True
        elif tag_lower == 'style':
            self.in_style = True
        elif tag_lower == 'meta':
            name = attr_dict.get('name', '').lower()
            prop = attr_dict.get('property', '').lower()
            content = attr_dict.get('content', '')
            if name == 'description':
                self.meta_description = content
            elif name == 'keywords':
                self.meta_keywords = content
            elif name == 'robots':
                self.meta_robots = content
            elif prop.startswith('og:'):
                self.open_graph[prop] = content
            elif name.startswith('twitter:'):
                self.twitter_cards[name] = content
        elif tag_lower == 'link':
            rel = attr_dict.get('rel', '').lower()
            href = attr_dict.get('href', '')
            if 'canonical' in rel and href:
                self.canonical_url = urljoin(self.base_url, href)
            elif 'alternate' in rel and 'hreflang' in attr_dict and href:
                self.hreflang_tags.append(
                    {
                        'lang': attr_dict['hreflang'].lower(),
                        'href': urljoin(self.base_url, href),
                    }
                )
        elif re.match(r'^h[1-6]$', tag_lower):
            self.in_heading = True
            self.current_heading_level = int(tag_lower[1])
            self.current_heading_parts = []
        elif tag_lower == 'a':
            self.in_anchor = True
            self.current_anchor_href = attr_dict.get('href')
            self.current_anchor_rel = attr_dict.get('rel', '').lower()
            self.current_anchor_parts = []
        elif tag_lower == 'img':
            src = attr_dict.get('src') or attr_dict.get('data-src') or ''
            alt = attr_dict.get('alt', '')
            has_alt = 'alt' in attr_dict
            if src:
                resolved_src = urljoin(self.base_url, src)
                self.images.append(
                    ImageRecord(
                        src=resolved_src,
                        alt=alt,
                        has_alt=has_alt,
                        width=attr_dict.get('width'),
                        height=attr_dict.get('height'),
                    )
                )

    def handle_endtag(self, tag: str) -> None:
        tag_lower = tag.lower()
        if tag_lower == 'title':
            self.in_title = False
            self.title = ' '.join(''.join(self.title_parts).split())
        elif tag_lower == 'script':
            self.in_script = False
            if self.in_jsonld:
                self.jsonld_raw_blocks.append(''.join(self.jsonld_parts))
                self.in_jsonld = False
                self.jsonld_parts = []
        elif tag_lower == 'style':
            self.in_style = False
        elif re.match(r'^h[1-6]$', tag_lower):
            if self.in_heading:
                text = ' '.join(''.join(self.current_heading_parts).split())
                if text:
                    self.headings.append(HeadingRecord(level=self.current_heading_level, text=text))
                self.in_heading = False
                self.current_heading_parts = []
        elif tag_lower == 'a':
            if self.in_anchor and self.current_anchor_href:
                raw_href = self.current_anchor_href.strip()
                if raw_href and not raw_href.startswith(('javascript:', 'mailto:', 'tel:', '#')):
                    resolved_url = urljoin(self.base_url, raw_href)
                    parsed_res = urlparse(resolved_url)
                    clean_target = parsed_res._replace(fragment='').geturl()
                    anchor_text = ' '.join(''.join(self.current_anchor_parts).split())
                    is_nofollow = 'nofollow' in self.current_anchor_rel

                    target_host = parsed_res.hostname.lower() if parsed_res.hostname else ''
                    is_internal = (
                        target_host == self.target_domain
                        or target_host.endswith('.' + self.target_domain)
                        or not target_host
                    )
                    link_rec = LinkRecord(
                        target_url=clean_target,
                        anchor_text=anchor_text,
                        is_internal=is_internal,
                        is_nofollow=is_nofollow,
                    )
                    if is_internal:
                        self.internal_links.append(link_rec)
                    else:
                        self.external_links.append(link_rec)
            self.in_anchor = False
            self.current_anchor_href = None
            self.current_anchor_parts = []

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_parts.append(data)
        elif self.in_jsonld:
            self.jsonld_parts.append(data)
        elif self.in_heading:
            self.current_heading_parts.append(data)
        elif self.in_anchor:
            self.current_anchor_parts.append(data)

        if not self.in_script and not self.in_style and not self.in_jsonld:
            tokens = data.split()
            if tokens:
                self.text_tokens.extend(tokens)


def _extract_structured_data(raw_blocks: list[str]) -> tuple[list[str], bool, list[dict[str, Any]]]:
    """Parse JSON-LD blocks and extract declared schema.org types."""
    types: list[str] = []
    blocks: list[dict[str, Any]] = []
    is_valid = True

    for raw in raw_blocks:
        clean = raw.strip()
        if not clean:
            continue
        try:
            data = json.loads(clean)
            if isinstance(data, dict):
                blocks.append(data)
                _collect_schema_types(data, types)
            elif isinstance(data, list):
                for item in data:
                    if isinstance(item, dict):
                        blocks.append(item)
                        _collect_schema_types(item, types)
        except Exception:
            is_valid = False

    return sorted(set(types)), is_valid, blocks


def _collect_schema_types(obj: dict[str, Any], types: list[str]) -> None:
    if '@type' in obj:
        val = obj['@type']
        if isinstance(val, str):
            types.append(val)
        elif isinstance(val, list):
            types.extend(str(v) for v in val)
    if '@graph' in obj and isinstance(obj['@graph'], list):
        for sub in obj['@graph']:
            if isinstance(sub, dict):
                _collect_schema_types(sub, types)


def parse_page_record(
    fetch_result: FetchResult,
    target_domain: str,
    depth: int = 0,
    discovery_source: str = 'seed',
    robots_blocked: bool = False,
) -> PageRecord:
    """Transform fetch result and HTML into a fully structured immutable PageRecord."""
    url = fetch_result.url
    final_url = fetch_result.final_url
    status = fetch_result.status_code

    if robots_blocked:
        return PageRecord(
            url=url,
            final_url=final_url,
            status_code=status,
            depth=depth,
            discovery_source=discovery_source,
            is_indexable=False,
            indexability_reason='blocked_by_robots',
            crawl_error='Blocked by robots.txt',
        )

    if fetch_result.error or status == 0:
        return PageRecord(
            url=url,
            final_url=final_url,
            status_code=status,
            depth=depth,
            discovery_source=discovery_source,
            is_indexable=False,
            indexability_reason='unreachable' if status == 0 else f'http_{status}',
            response_time_ms=fetch_result.response_time_ms,
            redirect_chain=fetch_result.redirect_chain,
            crawl_error=fetch_result.error or f'HTTP {status}',
        )

    parser = SEOHtmlParser(base_url=final_url, target_domain=target_domain)
    if fetch_result.body and (not fetch_result.content_type or 'html' in fetch_result.content_type):
        try:
            parser.feed(fetch_result.body)
        except Exception:
            pass

    schema_types, schema_valid, schema_blocks = _extract_structured_data(parser.jsonld_raw_blocks)

    title = parser.title
    title_len = len(title) if title else 0
    desc = parser.meta_description
    desc_len = len(desc) if desc else 0
    keywords = parser.meta_keywords
    meta_robots = parser.meta_robots
    x_robots = fetch_result.x_robots_tag

    h1_headings = [h for h in parser.headings if h.level == 1]
    h2_headings = [h for h in parser.headings if h.level == 2]
    h1_count = len(h1_headings)
    h2_count = len(h2_headings)
    missing_h1 = h1_count == 0
    multiple_h1 = h1_count > 1
    # Check for skipped heading levels
    skipped_levels = False
    prev_level = 0
    for h in parser.headings:
        if prev_level > 0 and h.level > prev_level + 1:
            skipped_levels = True
            break
        prev_level = h.level

    words = parser.text_tokens
    word_count = len(words)
    preview = ' '.join(words[:50]) if words else ''
    content_hash = hashlib.sha256(' '.join(words).encode('utf-8')).hexdigest() if words else None

    missing_alt = sum(1 for img in parser.images if not img.has_alt or not img.alt.strip())

    is_indexable = True
    index_reason = 'indexable'

    if status >= 400:
        is_indexable = False
        index_reason = 'client_error' if status < 500 else 'server_error'
    elif status in (301, 302, 303, 307, 308):
        is_indexable = False
        index_reason = 'redirect'
    elif meta_robots and 'noindex' in meta_robots.lower():
        is_indexable = False
        index_reason = 'noindex_meta'
    elif x_robots and 'noindex' in x_robots.lower():
        is_indexable = False
        index_reason = 'noindex_header'
    elif parser.canonical_url and parser.canonical_url.rstrip('/') != final_url.rstrip('/'):
        is_indexable = False
        index_reason = 'canonicalized'

    canonical_resolved = True
    if parser.canonical_url and parser.canonical_url.rstrip('/') != final_url.rstrip('/'):
        canonical_resolved = False

    return PageRecord(
        url=url,
        final_url=final_url,
        status_code=status,
        depth=depth,
        discovery_source=discovery_source,
        is_indexable=is_indexable,
        indexability_reason=index_reason,
        canonical_url=parser.canonical_url,
        canonical_resolved=canonical_resolved,
        title=title,
        title_length=title_len,
        meta_description=desc,
        meta_description_length=desc_len,
        meta_keywords=keywords,
        meta_robots=meta_robots,
        x_robots_tag=x_robots,
        language=parser.language,
        word_count=word_count,
        content_hash=content_hash,
        text_preview=preview,
        response_time_ms=fetch_result.response_time_ms,
        content_type=fetch_result.content_type,
        content_length=fetch_result.content_length,
        redirect_chain=fetch_result.redirect_chain,
        headings=parser.headings,
        h1_count=h1_count,
        h2_count=h2_count,
        missing_h1=missing_h1,
        multiple_h1=multiple_h1,
        headings_skipped_levels=skipped_levels,
        links_out_internal=parser.internal_links,
        links_out_external=parser.external_links,
        images=parser.images,
        images_missing_alt_count=missing_alt,
        structured_data_types=schema_types,
        structured_data_valid=schema_valid,
        structured_data_blocks=schema_blocks,
        hreflang_tags=parser.hreflang_tags,
        open_graph=parser.open_graph,
        twitter_cards=parser.twitter_cards,
    )
