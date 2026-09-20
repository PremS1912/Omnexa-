# Competitor & Market Intelligence Architecture

**Status:** Completed — Phase 20 (M8 Intelligence).

---

## 1. Purpose

Phase 20 delivers full **Competitor & Market Intelligence** to Omnexa, enabling multi-tenant tracking of rival domains, competitive search positioning, automated keyword and content gap identification, market visibility and Share of Voice (SOV) calculation, cross-domain benchmarking, and automated signal detection.

It feeds directly into Phase 21 (Trend Intelligence) and Phase 22 (Daily Opportunity Engine).

---

## 2. Pipeline & Normalisation

```
 Tracked Competitor Domains          Target Market Definitions
           │                                     │
           ▼                                     ▼
 ┌─────────────────────┐               ┌─────────────────────┐
 │  Keyword Rankings   │               │   Market SOV &      │
 │  Ingestion / SERP   │               │   Visibility Curve  │
 └─────────┬───────────┘               └─────────┬───────────┘
           │                                     │
           ├─────────────────┬───────────────────┤
           ▼                 ▼                   ▼
    Keyword Gaps       Content Gaps       Market Signals
  (missing/weak/opp)   (topic cluster)   (threats/shifts)
           │                 │                   │
           └─────────────────┼───────────────────┘
                             │
                             ▼
              Unified Metric Observations
         entity · metric · value · bucket · source
                             │
                             ▼
             Daily Opportunity Engine (P22)
```

---

## 3. Data Model & Storage

1. **`competitors` Table:**
   - Multi-tenant tracked rival entity (`id`, `organization_id`, `domain`, `name`, `description`, `target_markets`, `status`, `latest_crawl_id`, `metrics_summary`, `metadata_json`, timestamps).
   - Enforces unique `(organization_id, domain)`.
2. **`markets` Table:**
   - Target regional / linguistic market definitions (`id`, `organization_id`, `name`, `market_key`, `region`, `language`, `industry`, `target_keywords`, `competitor_ids`, `metadata_json`, timestamps).
   - Enforces unique `(organization_id, market_key)`.
3. **`competitor_keyword_rankings` Table:**
   - Competitor search performance observations (`id`, `organization_id`, `competitor_id`, `keyword`, `position`, `search_volume`, `difficulty`, `url`, `time_bucket`, `source`, `confidence`, `created_at`).
4. **`market_signals` Table:**
   - Actionable signals and threats (`id`, `organization_id`, `market_id`, `signal_type`, `title`, `description`, `severity`, `entity_type`, `entity_id`, `data`, `detected_at`, `created_at`).

---

## 4. Gap Analysis & Visibility Formulation

### 4.1 Keyword Gap Taxonomy
- **`missing_keywords`**: Competitor holds a ranking position while the organization has no recorded rank.
- **`weak_keywords`**: Organization ranks worse than the competitor (`org_pos > competitor_pos + 1.0`).
- **`strong_keywords`**: Organization ranks higher than the competitor (`competitor_pos > org_pos + 1.0`).
- **`shared_keywords`**: Comparable ranking positions (`|org_pos - competitor_pos| <= 1.0`).

### 4.2 Opportunity Scoring
Deterministic opportunity score is calculated as:
$$\text{Score} = \text{round}\left( \frac{\text{Volume}}{100.0} \times \left(1.0 - \frac{\text{Difficulty}}{100.0}\right) \times \text{PositionFactor}, 2\right)$$

### 4.3 Share of Voice (SOV)
Calculated across market target keywords using SERP position click-through curves:
$$\text{Weight}(pos) = \begin{cases} 0.32 & pos \le 1 \\ 0.16 & pos \le 2 \\ 0.10 & pos \le 3 \\ 0.06 & pos \le 5 \\ 0.03 & pos \le 10 \\ 0.01 & pos > 10 \end{cases}$$

$$\text{SOV}_{\%} = \frac{\text{Visibility}_{\text{entity}}}{\sum \text{Visibility}_{\text{all}}} \times 100$$

---

## 5. Background Jobs

- **`competitor.analyze_gap`**: Asynchronously evaluates cross-domain keyword and content gaps and triggers signal detection.
- **`competitor.sync_metrics`**: Refreshes competitor summary metrics and market signals.
