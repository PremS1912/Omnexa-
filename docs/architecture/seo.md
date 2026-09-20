# SEO Architecture

**Status:** Technical crawler implemented in Phase 18; Search Console & external performance data sources implemented in Phase 19.

---

## 1. Purpose

OMNEXA's SEO capability is a technical analysis platform: crawl a site, understand its structure,
find what is wrong with it, and explain what to do about it.

The goal is Screaming-Frog-class technical coverage implemented as **OMNEXA's own architecture**. No
proprietary software is copied, decompiled or reverse-engineered.

---

## 2. Pipeline

```
Seed URLs
    │
    ▼
Frontier ── robots.txt · crawl-delay · per-host concurrency · politeness budget
    │
    ▼
Fetcher ── pooled · rate-limited · redirect-aware · retry-aware · conditional requests
    │
    ▼
Renderer ── static HTML first; headless rendering as an opt-in second pass for JS sites
    │
    ▼
Parser ──► PageRecord (structured, per-URL)
    │
    ▼
Analysers ── declarative rules over PageRecord and the link graph
    │
    ▼
Store ── crawl → page → link → issue  (append-only, partitioned per crawl)
    │
    ▼
Reporting ── summaries, issue lists, exports, comparisons between crawls
```

---

## 3. Crawl governance

Crawling someone else's site is a privilege, and behaving badly is both unethical and
self-defeating — it gets the crawler blocked.

| Rule | Detail |
|---|---|
| **robots.txt is respected** | Fetched, parsed and obeyed, including per-agent rules |
| **crawl-delay is honoured** | Both the declared delay and a conservative default |
| **Per-host concurrency is capped** | A crawl never overwhelms a single origin |
| **The user agent is identifiable** | It names OMNEXA and provides a contact route |
| **Crawl scope is explicit** | Domains, subdomains, path prefixes and exclusion rules are declared before the crawl starts |
| **Crawl size is bounded** | A maximum page count and maximum duration, configurable per crawl |
| **Conditional requests are used** | `If-Modified-Since` and `ETag` avoid re-fetching unchanged pages |
| **Sitemaps are consumed** | `sitemap.xml` and `robots.txt` declarations seed the frontier |
| **Redirects are followed but recorded** | Chains are captured; loops are detected and abandoned |

---

## 4. PageRecord

Every analysed URL produces one structured record. This is the unit that everything downstream
operates on.

| Group | Fields |
|---|---|
| **Identity** | URL, final URL after redirects, canonical declared, canonical resolved |
| **Response** | Status code, redirect chain, content type, content length, response time |
| **Indexability** | robots meta, `X-Robots-Tag`, indexability verdict, reason |
| **Metadata** | Title, title length, meta description, description length, meta keywords (recorded, not scored) |
| **Structure** | Heading outline (levels and order), heading count, missing or multiple H1s |
| **Content** | Word count, language, main-content extraction, duplicate-content fingerprint |
| **Links out** | Internal links (target, anchor text, `nofollow`), external links, broken links |
| **Links in** | Internal inlinks (source, anchor text, count) — derived from the link graph |
| **Images** | Count, missing alt attributes, oversized images, responsive-image gaps |
| **Structured data** | JSON-LD, microdata and RDFa blocks, their types, and validation results |
| **Internationalisation** | `hreflang` declarations, return links, `lang` attributes |
| **Performance signals** | Server response time, transfer size, render-blocking resource counts |
| **Crawl facts** | Depth from seed, discovery source, whether it was fetched or skipped and why |

**Rules:** every field is derived from the response or explicitly marked as unavailable; a skipped URL
still produces a record, with the reason it was skipped; and records are immutable within a crawl so
two crawls can be compared honestly.

---

## 5. Link graph

Internal linking is often the highest-value technical finding on a site, so the graph is a first-class
output rather than a by-product.

The graph supports:

- **Orphan detection** — pages with no internal inlinks
- **Depth analysis** — how far each page is from the seed
- **Link equity distribution** — where internal links concentrate
- **Navigation versus contextual links** — distinguished where it is detectable
- **Broken internal links** — targets that 404 within the crawled site
- **Redirect chains in the graph** — links pointing at redirects rather than final URLs

---

## 6. Analysis rules

Issue detection is a **declarative rule engine** over `PageRecord` and the link graph.

| Rule group | Example rules |
|---|---|
| Indexability | Blocked by robots, canonicalised away, `noindex` present, indexed but canonical conflicts |
| Response | Client and server errors, redirect chains, redirect loops, soft 404s |
| Metadata | Missing or long titles, duplicate titles across URLs, missing descriptions, duplicate descriptions |
| Headings | Missing H1, multiple H1s, skipped heading levels, headings out of order |
| Content | Thin content, duplicate content clusters, near-duplicate detection |
| Links | Broken internal links, orphan pages, redirects in internal links, excessive outlinks |
| Images | Missing alt text, oversized images, unoptimised formats |
| Structured data | Invalid or incomplete markup, missing required properties, type mismatches |
| Internationalisation | Missing return links, conflicting `hreflang`, invalid region codes |
| URL structure | Excessive parameters, deep paths, uppercase or mixed-case inconsistencies, trailing-slash conflicts |

**Rules for rules:**

1. **A rule is data, not code.** Rules are declared with a severity, a category and a message, so
   coverage grows without touching the crawler.
2. **Every issue cites the evidence** — the URL plus the specific field or value that triggered it.
3. **Severity is earned** by an explanation of why it matters, not assigned arbitrarily.
4. **A rule never fires on missing data.** An unverifiable condition is reported as unverifiable, not
   as a failure.
5. **Rules are versioned** so issues can be attributed to the rule set that produced them.

---

## 7. Data sources beyond crawling

Crawl data answers "what is wrong with the site". External sources answer "how is it performing".

| Source | Phase | Data |
|---|---|---|
| Google Search Console | 19 | Queries, impressions, clicks, CTR, average position, indexing status, coverage |
| Web analytics | 19 | Sessions, conversions, landing-page performance |
| Keyword data | 19 | Volume, difficulty, intent, related terms |
| Backlink data | 19 | Referring domains, anchor distribution, link growth |
| Ranking data | 19 | Position tracking over time for target queries |

**Rules:** every external source is integrated through the framework in
[integrations.md](integrations.md) — no SEO code calls a provider directly; all sources are normalised
into shared structures so they can be joined with crawl data; and **the provenance of every metric is
recorded**, because a ranking number without a source and a date is not evidence.

---

## 8. Normalised intelligence structures

SEO, competitor, market, trend and opportunity analysis all operate over the same shape, so findings
can be ranked and compared across domains (Phase 20–22).

```
entity          what the observation is about  (url · domain · query · keyword · topic)
metric          what was measured               (position · volume · score · count)
value           the measurement
time bucket     when it was true
source          where it came from
confidence      how reliable it is
```

**Rule:** a finding without a source, a time bucket and a confidence is not admitted into the
intelligence layer. This is what makes an opportunity explainable months later.

---

## 9. Storage and retention

| Entity | Notes |
|---|---|
| **Crawl** | Configuration, start and end time, counts, status, rule-set version |
| **Page** | One row per URL per crawl. High volume — partitioned by crawl or by month |
| **Link** | Internal and external edges, with anchor text. Highest-volume table in the domain |
| **Issue** | Rule, severity, affected URL, evidence |

**Rules:** crawl data is **append-only** and attributed to its crawl, so history is comparable and a
stale crawl can be dropped cheaply; retention is explicit per entity; and a crawl is never mutated
after it completes.

---

## 10. Rendering JavaScript

Many sites render their content client-side. Handling that correctly is a capability, not a default.

- **The first pass is static HTML.** It is fast, cheap and honest about what a non-rendering crawler
  sees.
- **Rendering is an opt-in second pass**, run through the isolated browser runtime (Phase 15), never
  inside the crawler or the API process (ADR-0013).
- **Both results are retained and comparable**, because the difference between them is itself a
  finding — it is exactly what a search engine sees versus what a user sees.
- **Rendering is bounded** by time, page count and memory, and a page that fails to render is reported,
  not silently treated as empty.

---

## 11. Security and ethics

| Concern | Control |
|---|---|
| Crawling a site the user does not own | Scope declared explicitly; robots obeyed; the user is responsible for authority |
| Overloading an origin | Concurrency caps, delays, bounded crawl size |
| SSRF | Fetcher egress is restricted; private, link-local and metadata addresses are blocked after DNS resolution; fetched content is untrusted data (ADR-0010) |
| Malicious page content | The crawler never executes page scripts in the API process |
| Resource exhaustion | Crawl budgets on pages, duration, bytes and concurrency |
| Scraping prohibition | OMNEXA implements its own analyser; it does not copy or circumvent another product |

---

## 12. Testing

| Level | What is verified |
|---|---|
| Politeness | robots.txt obeyed, delays honoured, per-host concurrency capped |
| Frontier | Scope enforced, sitemaps consumed, exclusions applied, loops detected |
| Parsing | Every `PageRecord` field derived correctly from fixture pages |
| Link graph | Orphans, depth, broken links and redirect chains computed correctly |
| Rules | Each rule fires on its fixture and stays silent on the negative fixture |
| Rendering | Rendered and unrendered results both retained and correctly labelled |
| Storage | Crawl data is append-only and comparable between runs |
| Isolation | Crawling cannot reach private network ranges |

---

## 13. What this document does not cover

- Competitor and market comparison → Phase 20
- Trend discovery and scoring → [trend-intelligence.md](trend-intelligence.md)
- How findings become ranked recommendations → [opportunity-engine.md](opportunity-engine.md)
- Content generation from findings → Phase 23
- Integration framework mechanics → [integrations.md](integrations.md)
