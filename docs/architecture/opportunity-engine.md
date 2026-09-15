# Daily Opportunity Engine Architecture

**Status:** M0 — governance. The opportunity engine is introduced in Phase 22. Nothing here exists
yet.

---

## 1. Purpose

Every other intelligence capability in OMNEXA produces findings. The Daily Opportunity Engine answers
the only question a business owner actually asks:

**"What should I do today?"**

It takes normalised findings — SEO issues, keyword gaps, competitor movements, market signals, trend
momentum, backlink opportunities, content gaps and integration data — and returns a short, ranked,
explained list of actions with the evidence behind each one.

---

## 2. Position in the platform

```
   SEO          Competitors      Market         Trends        Integrations
 (Phase 18)      (Phase 20)     (Phase 20)     (Phase 21)       (Phase 16)
     │               │              │              │               │
     └───────────────┴──────────────┴──────────────┴───────────────┘
                                    │
                                    ▼
                    Normalised intelligence records
            entity · metric · value · time bucket · source · confidence
                                    │
                                    ▼
                    ┌───────────────────────────────┐
                    │  Daily Opportunity Engine     │
                    │  generate → score → rank      │
                    │  → explain → present          │
                    └───────────────┬───────────────┘
                                    │
                                    ▼
                     Ranked, evidence-backed recommendations
                                    │
                                    ▼
                     User approval ──► Workflow automation (P24)
                                    │
                                    ▼
                     Measurement ──► Learning
```

---

## 3. Opportunity generation

An **opportunity** is a typed record produced from one or more normalised findings.

| Field | Purpose |
|---|---|
| `id` | UUIDv7 identifier |
| `kind` | `content` · `seo` · `product` · `competitor` · `market` · `trend` · `backlink` · `technical` · `social` |
| `title` | Short, imperative description of the action |
| `rationale` | Why this action is worth doing, in plain language |
| `evidence` | The findings that produced it — each with its source and time bucket |
| `affected_entities` | URLs, keywords, topics or records this relates to |
| `effort` | Estimated effort |
| `expected_impact` | Estimated impact, with its basis |
| `confidence` | How reliable the estimate is |
| `urgency` | Whether there is a time window |
| `commercial_value` | Business value if it succeeds |
| `competition` | How contested the opportunity is |
| `dedupe_key` | Key used to merge overlapping candidates |

**Rules:**

1. **Every opportunity carries its evidence.** An opportunity with no evidence is discarded, not
   shown.
2. **Evidence retains source and time bucket.** A recommendation must be explainable months later.
3. **An opportunity is a proposal, never an action.** Generation has no side effects.
4. **Overlapping candidates are merged**, not duplicated. Three findings about one thin page produce
   one opportunity with three pieces of evidence.

---

## 4. Scoring

Each opportunity is scored on the dimensions below. Weights live in configuration, per organisation —
what matters to a SaaS business differs from what matters to a local retailer.

| Dimension | Meaning |
|---|---|
| **Expected impact** | How much this is likely to move the metric it targets |
| **Effort** | How much work it takes to complete |
| **Urgency** | Whether delaying reduces the value |
| **Confidence** | How certain the estimate is |
| **Commercial value** | Plausible revenue or cost impact |
| **Competition** | How contested the opportunity already is |
| **Business relevance** | How well it matches the declared market, audience and goals |

**Rules:**

1. **Weights are configuration**, tunable without redeployment.
2. **Scoring is deterministic.** The same inputs produce the same scores and the same order.
3. **An unknown dimension lowers confidence**, it does not default to a favourable value. Optimistic
   defaults are how a ranking system becomes a wish list.
4. **Effort is not free.** A high-impact, high-effort opportunity can rank below a moderate-impact,
   near-zero-effort one.
5. **Scores are versioned.** Changing the scoring model does not silently rewrite historical
   recommendations.

---

## 5. Ranking and the daily brief

```
candidates
    │
    ▼
score every candidate
    │
    ▼
merge and deduplicate overlapping candidates
    │
    ▼
rank
    │
    ▼
apply the daily cap              a short list is the product; a hundred items is noise
    │
    ▼
compose the brief                ranked items, each with rationale and evidence
```

**Rules:**

1. **The brief is bounded.** It returns a small, configured number of opportunities, not everything
   above a threshold.
2. **Every item is deterministic given the same inputs**, so the brief can be tested.
3. **Suppressed items are still recorded**, so "why is this not on my list" is answerable.
4. **The brief never pads itself.** Fewer genuine opportunities is a correct output.
5. **Items already actioned are excluded** from the current brief and remain visible in history.
6. **Stale opportunities expire.** An opportunity whose evidence is no longer valid is retired.

---

## 6. Explainability

| Requirement | Behaviour |
|---|---|
| **Rationale** | Every opportunity states why it exists, in plain language |
| **Evidence chain** | Every claim links to the findings and their sources |
| **Score breakdown** | Each dimension's contribution is visible |
| **Assumptions** | Estimates state what they assume |
| **Uncertainty** | Confidence is shown, not hidden behind a single number |
| **Reproducibility** | The same inputs and scoring version produce the same result |

**Rule:** if an opportunity cannot be explained, it is not presented. An unexplained recommendation
trains users to ignore recommendations.

---

## 7. Approval and execution

**The engine recommends. It never executes.**

```
opportunity presented
        │
        ▼
user reviews rationale and evidence
        │
        ├── dismiss ── reason recorded, feeds future ranking
        │
        ├── defer ──── stays available, removed from today's brief
        │
        └── approve ──► workflow automation (Phase 24)
                          │
                          ▼
                    execution, with the normal risk gating
                          │
                          ▼
                    measurement of the outcome
                          │
                          ▼
                    learning: ranking adjusts based on results
```

**Rules:**

1. **No opportunity executes without explicit approval**, per item.
2. **Approval is for a specific action**, not a category.
3. **Anything the action touches externally** carries the risk gating defined in
   [agents-and-tools.md](agents-and-tools.md) and [integrations.md](integrations.md).
4. **Dismissals and deferrals are recorded** as signal, so the ranking can improve.
5. **Outcomes are measured**, so the engine can learn which opportunities actually produced results
   rather than which ones scored well.

---

## 8. Learning

The engine improves only from measured outcomes, never from its own opinions.

- **Outcome measurement** records what happened after an approved action.
- **Acceptance patterns** influence ranking: consistently dismissed categories rank lower.
- **Prediction accuracy is tracked** — when the engine said "high impact", did impact materialise?
- **Learning never rewrites history.** Past recommendations and their recorded outcomes stay intact.
- **Weight changes are recorded** as configuration versions, so a ranking shift is explainable.

---

## 9. Storage

| Entity | Notes |
|---|---|
| **Opportunity** | One record per generated candidate, with its evidence links |
| **Evidence** | Links an opportunity to the findings that produced it |
| **Brief** | One record per brief generation, with the opportunity set and the scoring version |
| **Decision** | Approve, dismiss or defer, with who and when |
| **Outcome** | Measured result after execution |

**Rules:** opportunities and briefs are retained for comparison over time; decisions are immutable once
made; and outcomes reference the measurement window they cover.

---

## 10. Soundness rules

1. **No fabricated evidence.** If the data is thin, say so.
2. **No causation claims** from correlation alone.
3. **No ranking without a score breakdown.**
4. **No silent weight changes.**
5. **No automatic execution.** Ever.
6. **No padding.** An empty brief is honest; a padded one is not.
7. **No opportunity about data the organisation cannot act on.**

---

## 11. Testing

| Level | What is verified |
|---|---|
| Generation | Candidates are produced from findings; opportunities without evidence are discarded |
| Deduplication | Overlapping candidates merge into one with combined evidence |
| Scoring | Each dimension's calculation is reproducible from fixtures; weights applied correctly |
| Determinism | Identical inputs and scoring version produce an identical ranked list |
| Bounds | The brief respects its cap; suppression is recorded |
| Explainability | Every item returns rationale, evidence and score breakdown |
| Approval | Nothing executes without approval; approvals are per item |
| Expiry | Opportunities with invalid evidence are retired |
| Isolation | Opportunities are scoped per organisation and never cross tenants |

---

## 12. What this document does not cover

- How findings are produced → [seo.md](seo.md), [trend-intelligence.md](trend-intelligence.md),
  Phase 20
- Execution machinery → Phase 24
- Risk gating and approvals in depth → [agents-and-tools.md](agents-and-tools.md)
- Content generation from an approved content opportunity → Phase 23
- Model access for generating rationale text → [ai-gateway.md](ai-gateway.md)
