# Trend Intelligence Architecture

**Status:** M0 — governance. Trend intelligence is introduced in Phase 21. Nothing here exists yet.

---

## 1. Purpose

The Global Trending Topics Radar answers a harder question than "what is popular": **what is gaining
momentum, in this market, for this audience, in this language, right now — and is it worth acting
on?**

Absolute popularity is mostly noise. Yesterday's news has enormous volume and no commercial value.
A niche topic with a steep, sustained rise and commercial intent is worth far more.

---

## 2. Pipeline

```
Ingestion sources
   search trends · social · news · forums · marketplaces · industry feeds · reviews
        │
        ▼
Normalisation ──► TrendSignal
   topic · region · language · audience · source · time bucket · raw volume
        │
        ▼
Clustering and deduplication
   the same topic from many sources becomes one entity
        │
        ▼
Momentum scoring
   rate of change over stored history, never absolute volume
        │
        ▼
Multi-dimension scoring
   momentum · market relevance · language relevance · audience relevance ·
   competition · search opportunity · social opportunity · commercial intent
        │
        ▼
Trend store (time series) ──► Radar API ──► Opportunity Engine
```

---

## 3. TrendSignal

Every observation, from every source, is normalised into one shape. This is what makes heterogeneous
sources comparable and what makes momentum computable.

| Field | Purpose |
|---|---|
| `topic` | The normalised topic text |
| `topic_key` | A stable key for clustering equivalent topics |
| `region` | Geographic scope, or global |
| `language` | Language of the signal |
| `audience` | Audience or segment, where the source implies one |
| `source` | Which source produced it |
| `observed_at` | When the observation was made |
| `time_bucket` | The bucket the observation belongs to |
| `raw_volume` | The source's own measure, in the source's own units |
| `raw_metadata` | Source-specific fields, retained for traceability |

**Rules:**

1. **`raw_volume` is never compared across sources.** Units differ. Only normalised, bucketed
   observations are comparable.
2. **Language and region are mandatory**, not optional decorations. The same topic behaves differently
   in different markets.
3. **Every signal retains its source.** A trend that cannot name its origin is not usable.
4. **Signals are append-only.** History is what makes momentum possible.

---

## 4. Clustering and deduplication

"The same topic" is not the same string.

- **Clustering groups signals** that refer to the same subject, using normalised keys, aliases and
  similarity — so a topic appearing in twenty sources is one entity with twenty signals, not twenty
  competing trends.
- **Clusters are stable**: adding new signals refines a cluster rather than renaming it, so history
  stays attached.
- **Clusters carry their constituent signals**, so every score can be traced back to its evidence.
- **Ambiguous merges are not automatic.** Where confidence is low, signals remain separate rather than
  being merged into a misleading composite.

---

## 5. Momentum

Momentum is the rate of change of a topic's normalised signal over time, computed from stored
history.

| Rule | Detail |
|---|---|
| **Derived, never guessed** | Computed from stored buckets. There is no "trending" flag from a provider that is simply trusted |
| **Relative, not absolute** | A rise from 10 to 100 outranks a plateau at 10,000 |
| **Sustained, not spiky** | A single bucket spike is dampened; sustained growth is not |
| **Comparable within a scope** | Momentum is comparable within a region and language, not across them |
| **Defined over a window** | The window is explicit and configurable, and the window is recorded with the score |
| **Zero history is not zero momentum** | A topic with no prior history is reported as new, not as flat |

---

## 6. Multi-dimension scoring

Each trend is scored on the dimensions the platform exposes. The weights are configuration, not code,
so scoring is tunable without redeployment.

| Dimension | Question it answers |
|---|---|
| **Momentum** | Is it accelerating? |
| **Market relevance** | Does it relate to this business's market? |
| **Language relevance** | Is it expressed in a language this business serves? |
| **Audience relevance** | Does it concern this business's audience? |
| **Competition** | How crowded is the space already? |
| **Search opportunity** | Is there search demand without overwhelming competition? |
| **Social opportunity** | Is there receptive social distribution? |
| **Commercial intent** | Does engaging plausibly lead to revenue? |

**Rules:**

1. **Filters apply before scoring.** Language, region, market and audience filters remove irrelevant
   signals before they influence a score.
2. **Every score is explainable.** The contributing signals and the dimension inputs are returned with
   the trend, so a user can see why it scored as it did.
3. **Weights are per organisation.** Relevance is business-specific.
4. **No dimension is a black box.** Each has a documented, reproducible calculation.
5. **Scores are versioned**, so a change in scoring does not silently rewrite the past.

---

## 7. The Radar

The user-facing surface of trend intelligence.

| Capability | Behaviour |
|---|---|
| **Global view** | What is rising across all tracked sources, filtered by market, language and audience |
| **Regional view** | The same, scoped to a region |
| **Industry view** | Scoped to the business's declared market and industry |
| **Language view** | Explicit language scoping, including multilingual businesses |
| **Audience view** | Scoped to declared audience segments |
| **Explainability** | Every trend shows its contributing signals and dimension scores |
| **Drill-down** | From a trend to the underlying signals and their sources |
| **Watchlist** | Topics a business wants to follow over time |

---

## 8. Scheduling and cost

Trend collection is background work, not request-path work.

- **Collection runs on a schedule**, tuned per source's update cadence.
- **Scoring runs on a schedule**, after collection, over stored signals.
- **Collection is rate-limited and polite**, respecting source terms and limits.
- **Sources that fail are isolated**: one broken source degrades one dimension, not the whole radar.
- **Cost is bounded** by collecting only the declared scope, not "everything on the internet".

---

## 9. Storage

| Entity | Notes |
|---|---|
| **Signal** | Append-only, time-bucketed, high volume |
| **Cluster** | A topic entity plus its member signals |
| **Score** | Per cluster, per dimension, per time bucket, with the score version |
| **Watchlist entry** | A topic a business follows |

**Rules:** signals are partitioned by time because they are append-only and high volume; scores are
retained so movement can be charted; and retention is explicit per entity.

---

## 10. Soundness rules

These prevent the radar from becoming a generator of confident nonsense.

1. **A trend never claims causation.** "Rising" is not "will convert".
2. **A trend always names its sources** and their observation times.
3. **A trend with thin evidence is labelled as such**, not presented with the same confidence as a
   well-supported one.
4. **No trend is fabricated to fill a slot.** An empty radar is an acceptable output.
5. **Scoring weights are visible to the user**, so a surprising result can be understood.
6. **Changes to scoring are announced**, because a score that quietly changes meaning is a lie.

---

## 11. Testing

| Level | What is verified |
|---|---|
| Normalisation | Every source maps into a valid `TrendSignal` with mandatory fields |
| Clustering | Equivalent topics merge; unrelated topics do not; merges are stable across runs |
| Momentum | Computed from stored history; spikes dampened; no-history topics flagged as new |
| Dimensions | Each dimension's calculation is reproducible from fixtures |
| Filters | Language, region, market and audience filters apply before scoring |
| Explainability | Every score returns its contributing signals |
| Scheduling | Collection and scoring are idempotent per bucket |
| Degradation | A failing source does not break the radar |

---

## 12. What this document does not cover

- How trends become ranked actions → [opportunity-engine.md](opportunity-engine.md)
- Crawl-based and query-based findings → [seo.md](seo.md)
- Competitor and market baselines → Phase 20
- Integration framework mechanics → [integrations.md](integrations.md)
- Content creation from trends → Phase 23
