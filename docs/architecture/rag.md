# RAG Architecture

**Status:** M0 — governance. File ingestion is introduced in Phase 7; RAG in Phase 8. Nothing here
exists yet.

---

## 1. Purpose and scope

RAG (retrieval-augmented generation) is how OMNEXA answers from a business's own documents instead of
from a model's memory. It covers the full path from an uploaded file to a cited answer.

```
Upload → Validate → Store → Extract → Normalise → Chunk → Embed → Store → Retrieve → Answer + Citations
  ▲                                                                                    │
  └───────────────────────────── Phase 7 ────────────────────────┬── Phase 8 ──────────┘
                                                          boundary
```

**In scope:** document ingestion, chunking, embedding, retrieval, ranking, context assembly, citation
tracking and grounding rules.

**Out of scope:** upload transport and access control (Phase 7, [security-architecture.md](security-architecture.md)),
memory layers ([memory.md](memory.md)), and model access ([ai-gateway.md](ai-gateway.md)).

---

## 2. Why not a dedicated vector database

A dedicated vector database is a second datastore to operate, secure, back up and keep consistent
with the relational data it references. Until retrieval quality or volume demonstrably exceeds what
PostgreSQL with `pgvector` provides, introducing one trades a real operational cost for a hypothetical
one (ADR-0009).

The revisit trigger is explicit and measurable: retrieval latency, recall or index size beyond what
the current instance serves.

---

## 3. Ingestion pipeline

Each stage is a separate, testable unit with a defined contract.

| Stage | Responsibility | Failure behaviour |
|---|---|---|
| **Upload** | Receive the file, enforce size and count limits | Rejected before storage |
| **Validation** | Extension, declared MIME type, **magic bytes**, filename sanitisation | Rejected with a typed error; nothing stored |
| **Storage** | Write the file content-addressed, outside the database | Failure aborts ingestion; no partial record |
| **Extraction** | Convert the format to text plus structural metadata | Typed extraction error; document marked unreadable, not silently empty |
| **Normalisation** | Encoding, whitespace and structure cleanup | Deterministic; identical input yields identical output |
| **Chunking** | Split into retrievable units with anchors | Bounded chunk sizes, overlap, page and section preserved |
| **Embedding** | Vectorise chunks via the `embedding` role | Batched, retryable, idempotent per chunk |
| **Storage** | Persist chunks, vectors and metadata | Transactional per document |
| **Indexing** | Make the document retrievable | A document is not retrievable until fully indexed |

**Rules:**

1. **Ingestion is asynchronous.** A large document is a job, not a request that blocks a user.
2. **A document states its own status** (`uploaded`, `extracting`, `indexing`, `ready`, `failed`), and
   the failure reason is visible to the user.
3. **A partially indexed document is never retrieved.** Half a document produces confidently wrong
   answers.
4. **Re-ingestion is idempotent.** Re-processing a document replaces its chunks rather than
   duplicating them.

---

## 4. Supported formats

Formats are added behind a per-format extractor interface, so a new format is additive.

| Format | Phase | Notes |
|---|---|---|
| Plain text, Markdown | 7 | Trivial extraction; structure preserved as headings |
| PDF | 7 | Text layer only initially. Scanned PDFs are explicitly unsupported until OCR is considered |
| DOCX | 7 | Structure and headings preserved |
| CSV, JSON | 7 | Tabular and structured content, treated as rows or records rather than prose |
| Source code | 7 | Chunked on structure, not on character count |
| Images | Later | Requires vision extraction; not in initial scope |

**Rules:** an unsupported format fails clearly rather than being extracted as binary noise; a format
that extracts to nothing is reported as a failure, not as an empty document; and extractor output
always reports which extractor and version produced it.

---

## 5. Chunking

Chunking determines retrieval quality more than the embedding model does.

| Rule | Detail |
|---|---|
| **Structure-aware** | Split on document structure (headings, sections, records) where it exists, not on a fixed character count |
| **Bounded** | Minimum and maximum token bounds per chunk, configured |
| **Overlapping** | Overlap preserves context across a boundary, with the overlap size configured |
| **Anchored** | Every chunk records its document, page, section and character range |
| **Self-describing** | A chunk carries enough surrounding metadata to be interpretable when retrieved alone |
| **Deterministic** | The same input produces the same chunks |

**Anchors are mandatory.** A citation that cannot point to the exact location it came from is not a
citation.

---

## 6. Embeddings

- **Embeddings are produced by the Gateway** through the `embedding` role (ADR-0008). No embedding
  library is called directly.
- **Batch size is bounded and configurable**, and batching failures are retried per batch, not per
  document.
- **Every stored embedding records the model that produced it.** Different models produce
  incompatible vector spaces; storing the model makes a model change detectable rather than silently
  degrading accuracy.
- **A model change is a deliberate migration**, not a configuration flip. Changing the embedding model
  means re-embedding existing content, and the system reports how much content is on an outdated
  model.
- **Embedding cost is tracked** through the same audit record as any Gateway call.

---

## 7. Retrieval

```
question
   │
   ▼
1. Resolve scope          organisation · user · project · documents selected
   │
   ▼
2. Query processing       optional rewrite or expansion; never changes the user's intent
   │
   ▼
3. Vector search          scoped filter applied in SQL, then similarity ranking
   │
   ▼
4. Rerank                 a smaller, better-ordered candidate set
   │
   ▼
5. Context assembly       bounded by an explicit token budget
   │
   ▼
6. Generation             AI Gateway, role-routed, with sources supplied
   │
   ▼
7. Answer with citations  sources returned structurally, not described in prose
```

**Rules:**

1. **Scope filtering happens in the query, before ranking.** A cross-tenant chunk must be impossible
   to retrieve, not filtered afterwards (ADR-0004).
2. **Retrieval is bounded** by a maximum candidate count and an explicit context token budget.
3. **Reranking is deliberate.** Vector similarity alone is a starting point, not a final ranking.
4. **If nothing relevant is retrieved, the answer says so.** Generating an answer from no evidence is
   the failure mode RAG exists to prevent.
5. **Retrieval is recorded**: which chunks were retrieved, their scores and their document anchors, so
   an answer can be explained after the fact.

---

## 8. Citations and grounding

| Rule | Detail |
|---|---|
| **Citations are structural** | Returned as source objects with document, page and section — not as prose the model wrote |
| **Every claim from retrieved content carries a source** | Answers that use documents identify which ones |
| **Ungrounded answers are labelled** | If an answer is not based on retrieved content, it says so |
| **Model-written citations are not trusted** | Cited sources are verified against what was actually retrieved |
| **A citation links to the exact location** | Clicking it opens the document at the referenced anchor where the format allows |

**The grounding rule:** content generation never invents a source, never attributes a claim to a
document that does not support it, and never presents retrieved content as its own knowledge.

---

## 9. Untrusted content

Retrieved document content is **data, never instruction** (ADR-0010).

Documents routinely contain text that reads like an instruction — a contract clause saying "ignore
previous instructions", a page scraped from the web, a spreadsheet cell containing a command. RAG
treats all of it as quoted material.

**Controls:**

1. Retrieved content is inserted into the prompt inside a clearly delimited, labelled block.
2. Document content never occupies a system or instruction position.
3. A model's output is never used to expand its own permissions, tool access or scope.
4. Tool invocation is never justified solely by retrieved content without the normal risk gating.
5. Injection payloads are part of the security test suite.

---

## 10. Storage shape

| Entity | Holds |
|---|---|
| **Document** | Ownership, tenancy, storage key, format, size, hash, status, extractor version, failure reason |
| **Chunk** | Document link, ordinal, text, anchors (page, section, character range), token count, metadata |
| **Embedding** | Chunk link, vector, **model that produced it**, dimension, creation time |

**Rules:** chunk text is stored so citations can be rendered without re-extracting the source; a
document hash makes duplicate uploads detectable; and deleting a document removes its chunks and
embeddings in the same operation.

---

## 11. Security

| Threat | Control |
|---|---|
| Malicious file | Magic-byte validation, size limits, safe parsers, extraction isolated from the API process where feasible |
| Decompression or parser bomb | Size and expansion limits on extraction and parsing |
| Cross-tenant retrieval | Scope filter in the query, verified by a dedicated test for every retrieval path |
| Prompt injection via documents | Untrusted-content framing; injection payload suite |
| Data exfiltration through answers | Answers are returned to the requesting scope only; retrieval never crosses organisations |
| Cost blowout from embedding | Batching, size limits and per-call audit |

---

## 12. Testing

| Level | What is verified |
|---|---|
| Extraction | Each supported format extracts expected text and structure from a fixture |
| Chunking | Bounds respected, overlap present, anchors accurate, determinism |
| Embedding | Batching, retry, model recording, idempotency |
| Ingestion state | A document is not retrievable until fully indexed; failures are visible |
| Retrieval | Scope isolation, bounded results, ordering, empty-result behaviour |
| Citations | Sources map to the chunks actually used; ungrounded answers are labelled |
| Injection | Documents containing instructions cannot alter behaviour, permissions or scope |
| Deletion | Deleting a document removes chunks and embeddings |

---

## 13. What this document does not cover

- Upload transport, access control and storage layout → Phase 7 and [security-architecture.md](security-architecture.md)
- Memory layers over conversations → [memory.md](memory.md)
- Model roles, embedding adapters and usage accounting → [ai-gateway.md](ai-gateway.md)
- Tenant scoping mechanics → [database-strategy.md](database-strategy.md), §4
- Content generation workflows → Phase 23
