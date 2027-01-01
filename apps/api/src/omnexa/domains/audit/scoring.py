"""Deterministic website-audit scoring.

Parses fetched HTML with the stdlib ``html.parser`` and applies a
fixed rubric: five categories (content, ux, seo, trust, performance),
each 0-10, overall = mean. Every point lost to a missing/weak signal
produces a finding with concrete evidence and a fix, so the report
explains itself. No AI, no randomness: same snapshot, same report.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlparse

from omnexa.domains.audit.fetcher import FetchedPage, SiteSnapshot

CATEGORIES = ("content", "ux", "seo", "trust", "performance")
_SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


@dataclass
class PageSignals:
    url: str
    title: str | None = None
    meta_description: str | None = None
    canonical: str | None = None
    og_tags: dict[str, str] = field(default_factory=dict)
    has_json_ld: bool = False
    lang: str | None = None
    has_viewport: bool = False
    has_charset: bool = False
    has_favicon: bool = False
    headings: dict[str, int] = field(default_factory=dict)
    h1_texts: list[str] = field(default_factory=list)
    images_total: int = 0
    images_with_alt: int = 0
    internal_links: int = 0
    external_links: int = 0
    has_contact_link: bool = False
    has_about_link: bool = False
    has_privacy_link: bool = False
    email: str | None = None
    word_count: int = 0

    @property
    def alt_coverage(self) -> float:
        if self.images_total == 0:
            return 1.0
        return self.images_with_alt / self.images_total


class _SignalParser(HTMLParser):
    def __init__(self, page_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.signals = PageSignals(url=page_url)
        self._host = (urlparse(page_url).hostname or "").lower()
        self._in_title = False
        self._title_parts: list[str] = []
        self._in_h1 = False
        self._h1_parts: list[str] = []
        self._ignored_depth = 0  # inside script/style
        self._anchor_href: str | None = None
        self._anchor_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = {k.lower(): (v or "") for k, v in attrs}
        s = self.signals
        if tag in ("script", "style"):
            self._ignored_depth += 1
            if tag == "script" and attr.get("type", "").lower() == "application/ld+json":
                s.has_json_ld = True
        elif tag == "html":
            s.lang = attr.get("lang") or None
        elif tag == "title":
            self._in_title = True
        elif tag == "meta":
            name = (attr.get("name") or attr.get("property") or "").lower()
            content = attr.get("content", "").strip()
            if name == "description" and content:
                s.meta_description = content
            elif name == "viewport" and content:
                s.has_viewport = True
            elif name.startswith("og:") and content:
                s.og_tags[name] = content
            if attr.get("charset"):
                s.has_charset = True
        elif tag == "link":
            rel = attr.get("rel", "").lower()
            if "canonical" in rel and attr.get("href"):
                s.canonical = attr["href"]
            if "icon" in rel:
                s.has_favicon = True
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            s.headings[tag] = s.headings.get(tag, 0) + 1
            if tag == "h1":
                self._in_h1 = True
                self._h1_parts = []
        elif tag == "img":
            s.images_total += 1
            if attr.get("alt", "").strip():
                s.images_with_alt += 1
        elif tag == "a":
            self._anchor_href = attr.get("href", "")
            self._anchor_text = []

    def handle_endtag(self, tag: str) -> None:
        s = self.signals
        if tag in ("script", "style") and self._ignored_depth > 0:
            self._ignored_depth -= 1
        elif tag == "title":
            self._in_title = False
            title = " ".join("".join(self._title_parts).split())
            s.title = title or None
        elif tag == "h1" and self._in_h1:
            self._in_h1 = False
            text = " ".join("".join(self._h1_parts).split())
            if text:
                s.h1_texts.append(text)
        elif tag == "a" and self._anchor_href is not None:
            self._record_link(self._anchor_href, " ".join(self._anchor_text))
            self._anchor_href = None
            self._anchor_text = []

    def _record_link(self, href: str, text: str) -> None:
        s = self.signals
        href = href.strip()
        if not href or href.startswith(("#", "javascript:", "tel:")):
            return
        if href.lower().startswith("mailto:"):
            if s.email is None:
                s.email = href[7:].split("?")[0] or None
            s.has_contact_link = True
            return
        absolute = urljoin(s.url, href)
        parsed = urlparse(absolute)
        if parsed.scheme not in ("http", "https"):
            return
        if (parsed.hostname or "").lower() == self._host:
            s.internal_links += 1
        else:
            s.external_links += 1
        haystack = f"{parsed.path.lower()} {text.lower()}"
        if "contact" in haystack:
            s.has_contact_link = True
        if "about" in haystack:
            s.has_about_link = True
        if "privacy" in haystack:
            s.has_privacy_link = True

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._title_parts.append(data)
        if self._in_h1:
            self._h1_parts.append(data)
        if self._anchor_href is not None:
            self._anchor_text.append(data)
        if self._ignored_depth == 0 and not self._in_title:
            self.signals.word_count += len(data.split())


def parse_page(page: FetchedPage) -> PageSignals:
    parser = _SignalParser(page.final_url)
    try:
        parser.feed(page.body)
        parser.close()
    except Exception:  # malformed HTML: keep whatever was parsed
        pass
    signals = parser.signals
    if signals.email is None:
        match = _EMAIL_RE.search(page.body)
        if match:
            signals.email = match.group(0)
    return signals


@dataclass
class AuditOutcome:
    status: str  # completed | failed
    overall_score: float
    scores: dict[str, float]
    findings: list[dict[str, str]]
    top_fixes: list[str]
    evidence: dict[str, Any]
    pages_sampled: int


def _finding(category: str, severity: str, title: str, evidence: str, fix: str) -> dict[str, str]:
    return {
        "category": category,
        "severity": severity,
        "title": title,
        "evidence": evidence,
        "fix": fix,
    }


def _clamp(value: float) -> float:
    return round(max(0.0, min(10.0, value)), 1)


def score_site(snapshot: SiteSnapshot) -> AuditOutcome:
    """Score a fetched snapshot. A missing homepage is a failed audit."""
    homepage = snapshot.homepage
    if homepage is None or not homepage.ok:
        evidence: dict[str, Any] = {
            "requested_url": snapshot.requested_url,
            "error": snapshot.error or "Homepage could not be fetched.",
        }
        if homepage is not None:
            evidence["http_status"] = homepage.status_code
            evidence["final_url"] = homepage.final_url
            evidence["response_time_ms"] = homepage.response_time_ms
        fix = "Make sure the site is reachable over HTTPS and returns HTTP 200 for the homepage."
        return AuditOutcome(
            status="failed",
            overall_score=0.0,
            scores=dict.fromkeys(CATEGORIES, 0.0),
            findings=[
                _finding(
                    "performance",
                    "critical",
                    "Site could not be reached",
                    evidence["error"],
                    fix,
                )
            ],
            top_fixes=[fix],
            evidence=evidence,
            pages_sampled=0,
        )

    signals = parse_page(homepage)
    sampled_signals = [parse_page(page) for page in snapshot.sampled]
    is_https = urlparse(homepage.final_url).scheme == "https"
    findings: list[dict[str, str]] = []
    scores: dict[str, float] = {}

    # --- SEO (10): title 2, meta description 2, canonical 1, OG 1,
    # JSON-LD 1, single H1 1, robots.txt 1, sitemap.xml 1.
    seo = 0.0
    if signals.title:
        seo += 2.0 if 10 <= len(signals.title) <= 60 else 1.0
        if not 10 <= len(signals.title) <= 60:
            findings.append(
                _finding(
                    "seo",
                    "low",
                    "Title tag length is not ideal",
                    f"Homepage title is {len(signals.title)} characters: {signals.title!r}.",
                    "Keep the title between 10 and 60 characters so it is not truncated in search results.",
                )
            )
    else:
        findings.append(
            _finding(
                "seo",
                "high",
                "Missing title tag",
                "The homepage has no <title> element.",
                "Add a descriptive <title> (10-60 characters) naming the business and what it offers.",
            )
        )
    if signals.meta_description:
        seo += 2.0 if 50 <= len(signals.meta_description) <= 160 else 1.0
        if not 50 <= len(signals.meta_description) <= 160:
            findings.append(
                _finding(
                    "seo",
                    "low",
                    "Meta description length is not ideal",
                    f"Meta description is {len(signals.meta_description)} characters.",
                    "Write a 50-160 character meta description that summarises the page and invites the click.",
                )
            )
    else:
        findings.append(
            _finding(
                "seo",
                "medium",
                "Missing meta description",
                "The homepage has no meta description.",
                "Add a 50-160 character meta description summarising the page.",
            )
        )
    if signals.canonical:
        seo += 1.0
    else:
        findings.append(
            _finding(
                "seo",
                "low",
                "No canonical URL",
                "The homepage does not declare a rel=canonical link.",
                "Add a self-referencing canonical link so search engines index one URL per page.",
            )
        )
    if {"og:title", "og:description"} <= signals.og_tags.keys():
        seo += 1.0
    else:
        findings.append(
            _finding(
                "seo",
                "medium",
                "Missing Open Graph tags",
                f"Found Open Graph tags: {sorted(signals.og_tags) or 'none'}.",
                "Add og:title, og:description and og:image so shared links show a proper preview.",
            )
        )
    if signals.has_json_ld:
        seo += 1.0
    else:
        findings.append(
            _finding(
                "seo",
                "low",
                "No structured data (JSON-LD)",
                "No application/ld+json script was found on the homepage.",
                "Add JSON-LD structured data (e.g. Organization / LocalBusiness) describing the business.",
            )
        )
    h1_count = signals.headings.get("h1", 0)
    if h1_count == 1:
        seo += 1.0
    else:
        findings.append(
            _finding(
                "seo",
                "medium",
                "Homepage should have exactly one H1",
                f"Found {h1_count} H1 heading(s) on the homepage.",
                "Use exactly one H1 that states the main offer, and H2/H3 for sub-sections.",
            )
        )
    if snapshot.robots is not None:
        seo += 1.0
    else:
        findings.append(
            _finding(
                "seo",
                "medium",
                "No robots.txt",
                "GET /robots.txt did not return a usable file.",
                "Publish a robots.txt that allows crawling and points to the sitemap.",
            )
        )
    if snapshot.sitemap is not None:
        seo += 1.0
    else:
        findings.append(
            _finding(
                "seo",
                "medium",
                "No sitemap.xml",
                "GET /sitemap.xml (and any robots-declared sitemap) did not return a usable file.",
                "Publish a sitemap.xml listing the important pages and reference it from robots.txt.",
            )
        )
    if sampled_signals:
        missing_titles = sum(1 for s in sampled_signals if not s.title)
        missing_meta = sum(1 for s in sampled_signals if not s.meta_description)
        if missing_titles:
            findings.append(
                _finding(
                    "seo",
                    "medium",
                    "Sampled pages missing title tags",
                    f"{missing_titles} of {len(sampled_signals)} sampled sitemap pages have no <title>.",
                    "Give every page a unique, descriptive title tag.",
                )
            )
        if missing_meta:
            findings.append(
                _finding(
                    "seo",
                    "low",
                    "Sampled pages missing meta descriptions",
                    f"{missing_meta} of {len(sampled_signals)} sampled sitemap pages have no meta description.",
                    "Give every important page its own meta description.",
                )
            )
    scores["seo"] = _clamp(seo)

    # --- Content (10): word count 3, sub-headings 2, internal links 2,
    # external links 1, image alt coverage 2.
    content = 0.0
    if signals.word_count >= 300:
        content += 3.0
    elif signals.word_count >= 150:
        content += 2.0
    elif signals.word_count >= 50:
        content += 1.0
    if signals.word_count < 300:
        findings.append(
            _finding(
                "content",
                "high" if signals.word_count < 50 else "medium",
                "Thin homepage content",
                f"The homepage has about {signals.word_count} words of visible text.",
                "Explain what you offer, who it is for and why to choose you — aim for at least 300 words.",
            )
        )
    sub_headings = sum(signals.headings.get(tag, 0) for tag in ("h2", "h3"))
    if sub_headings >= 2:
        content += 2.0
    elif sub_headings == 1:
        content += 1.0
    else:
        findings.append(
            _finding(
                "content",
                "medium",
                "No sub-headings to structure the page",
                "The homepage has no H2/H3 headings.",
                "Break the page into sections with descriptive H2 headings visitors can scan.",
            )
        )
    if signals.internal_links >= 5:
        content += 2.0
    elif signals.internal_links >= 1:
        content += 1.0
    else:
        findings.append(
            _finding(
                "content",
                "medium",
                "No internal links",
                "The homepage does not link to any other page on the site.",
                "Link to your key pages (services, about, contact) from the homepage.",
            )
        )
    if signals.external_links >= 1:
        content += 1.0
    if signals.images_total == 0:
        content += 1.0
        findings.append(
            _finding(
                "content",
                "low",
                "No images on the homepage",
                "The homepage contains no <img> elements.",
                "Add relevant photos of your work, team or products to build confidence.",
            )
        )
    else:
        content += 2.0 * signals.alt_coverage
        if signals.alt_coverage < 1.0:
            findings.append(
                _finding(
                    "content",
                    "medium" if signals.alt_coverage < 0.5 else "low",
                    "Images missing alt text",
                    f"{signals.images_total - signals.images_with_alt} of "
                    f"{signals.images_total} homepage images have no alt text.",
                    "Add short descriptive alt text to every meaningful image (accessibility and image search).",
                )
            )
    scores["content"] = _clamp(content)

    # --- UX (10): viewport 3, lang 2, charset 1, favicon 1,
    # navigation depth (internal links >= 3) 2, HTTPS 1.
    ux = 0.0
    if signals.has_viewport:
        ux += 3.0
    else:
        findings.append(
            _finding(
                "ux",
                "high",
                "Not mobile-friendly (no viewport meta)",
                'The homepage has no <meta name="viewport">, so phones render it zoomed out.',
                'Add <meta name="viewport" content="width=device-width, initial-scale=1"> and test on a phone.',
            )
        )
    if signals.lang:
        ux += 2.0
    else:
        findings.append(
            _finding(
                "ux",
                "low",
                "Missing html lang attribute",
                "The <html> element does not declare a language.",
                'Set lang on the <html> element (e.g. lang="en") for screen readers and search engines.',
            )
        )
    if signals.has_charset:
        ux += 1.0
    if signals.has_favicon:
        ux += 1.0
    else:
        findings.append(
            _finding(
                "ux",
                "low",
                "No favicon",
                "The homepage does not declare a favicon.",
                "Add a favicon so the site is recognisable in tabs, bookmarks and search results.",
            )
        )
    if signals.internal_links >= 3:
        ux += 2.0
    elif signals.internal_links >= 1:
        ux += 1.0
    if is_https:
        ux += 1.0
    scores["ux"] = _clamp(ux)

    # --- Trust (10): HTTPS 3, contact link 2, about link 1.5,
    # privacy link 2, visible email 1.5.
    trust = 0.0
    if is_https:
        trust += 3.0
    else:
        findings.append(
            _finding(
                "trust",
                "critical",
                "Site is not served over HTTPS",
                f"The homepage final URL is {homepage.final_url} (plain HTTP).",
                "Install a TLS certificate and redirect all HTTP traffic to HTTPS; browsers flag HTTP sites as not secure.",
            )
        )
    if signals.has_contact_link:
        trust += 2.0
    else:
        findings.append(
            _finding(
                "trust",
                "high",
                "No contact page or link",
                "No contact link was found on the homepage.",
                "Add a clearly labelled Contact page/link with phone, email and address.",
            )
        )
    if signals.has_about_link:
        trust += 1.5
    else:
        findings.append(
            _finding(
                "trust",
                "medium",
                "No about page or link",
                "No about link was found on the homepage.",
                "Add an About page saying who you are and why customers can trust you.",
            )
        )
    if signals.has_privacy_link:
        trust += 2.0
    else:
        findings.append(
            _finding(
                "trust",
                "medium",
                "No privacy policy link",
                "No privacy policy link was found on the homepage.",
                "Publish a privacy policy and link it from the footer.",
            )
        )
    if signals.email:
        trust += 1.5
    else:
        findings.append(
            _finding(
                "trust",
                "medium",
                "No visible email address",
                "No email address or mailto link was found on the homepage.",
                "Show a business email address visitors can write to.",
            )
        )
    scores["trust"] = _clamp(trust)

    # --- Performance (10): response time 4, HTML size 3,
    # compression 1.5, cache headers 1.5. Signals only — no browser run.
    performance = 0.0
    ms = homepage.response_time_ms
    if ms <= 500:
        performance += 4.0
    elif ms <= 1000:
        performance += 3.0
    elif ms <= 2000:
        performance += 2.0
    elif ms <= 4000:
        performance += 1.0
    if ms > 1000:
        findings.append(
            _finding(
                "performance",
                "high" if ms > 4000 else "medium",
                "Slow homepage response",
                f"The homepage took {ms} ms to respond.",
                "Speed up the server response (caching, a CDN, faster hosting) to under 1 second.",
            )
        )
    size_kb = homepage.size_bytes / 1024
    if size_kb <= 200:
        performance += 3.0
    elif size_kb <= 500:
        performance += 2.0
    elif size_kb <= 1024:
        performance += 1.0
    if size_kb > 500:
        findings.append(
            _finding(
                "performance",
                "medium",
                "Large homepage HTML",
                f"The homepage HTML is about {size_kb:.0f} KB"
                + (" (truncated at the audit size cap)." if homepage.truncated else "."),
                "Trim inline scripts/styles and page-builder bloat; keep homepage HTML under ~200 KB.",
            )
        )
    encoding = homepage.headers.get("content-encoding", "").lower()
    if any(token in encoding for token in ("gzip", "br", "deflate", "zstd")):
        performance += 1.5
    else:
        findings.append(
            _finding(
                "performance",
                "low",
                "No response compression detected",
                "The homepage response has no gzip/brotli Content-Encoding.",
                "Enable gzip or brotli compression on the server/CDN.",
            )
        )
    if homepage.headers.get("cache-control") or homepage.headers.get("etag"):
        performance += 1.5
    else:
        findings.append(
            _finding(
                "performance",
                "low",
                "No cache headers detected",
                "The homepage response has neither Cache-Control nor ETag.",
                "Send Cache-Control/ETag headers so repeat visits and CDNs can cache pages and assets.",
            )
        )
    scores["performance"] = _clamp(performance)

    findings.sort(key=lambda f: (_SEVERITY_ORDER[f["severity"]], CATEGORIES.index(f["category"])))
    top_fixes: list[str] = []
    for finding in findings:
        if finding["fix"] not in top_fixes:
            top_fixes.append(finding["fix"])
        if len(top_fixes) >= 5:
            break

    evidence = {
        "requested_url": snapshot.requested_url,
        "final_url": homepage.final_url,
        "http_status": homepage.status_code,
        "https": is_https,
        "redirect_count": homepage.redirect_count,
        "response_time_ms": homepage.response_time_ms,
        "homepage_size_bytes": homepage.size_bytes,
        "homepage_truncated": homepage.truncated,
        "title": signals.title,
        "meta_description": signals.meta_description,
        "canonical": signals.canonical,
        "open_graph_tags": sorted(signals.og_tags),
        "has_json_ld": signals.has_json_ld,
        "lang": signals.lang,
        "has_viewport": signals.has_viewport,
        "headings": signals.headings,
        "word_count": signals.word_count,
        "images_total": signals.images_total,
        "images_with_alt": signals.images_with_alt,
        "internal_links": signals.internal_links,
        "external_links": signals.external_links,
        "has_contact_link": signals.has_contact_link,
        "has_about_link": signals.has_about_link,
        "has_privacy_link": signals.has_privacy_link,
        "email": signals.email,
        "robots_txt_found": snapshot.robots is not None,
        "sitemap_found": snapshot.sitemap is not None,
        "sitemap_url_count": snapshot.sitemap_url_count,
        "sampled_pages": [
            {
                "url": page.final_url,
                "http_status": page.status_code,
                "title": sampled.title,
                "has_meta_description": sampled.meta_description is not None,
                "response_time_ms": page.response_time_ms,
            }
            for page, sampled in zip(snapshot.sampled, sampled_signals, strict=True)
        ],
        "skipped_pages": snapshot.skipped,
    }

    return AuditOutcome(
        status="completed",
        overall_score=_clamp(sum(scores.values()) / len(CATEGORIES)),
        scores={category: scores[category] for category in CATEGORIES},
        findings=findings,
        top_fixes=top_fixes,
        evidence=evidence,
        pages_sampled=1 + len(snapshot.sampled),
    )
