# ADR-0009 — pgvector for Embeddings in PostgreSQL

**Status:** Accepted — M0

---

## Context

OMNEXA will store and retrieve vector embeddings for RAG and memory. Embeddings are high-dimensional
floating-point vectors that must be searchable by similarity. This requires a vector database or a
database with vector capabilities.

Options include a dedicated vector store (e.g., Pinecone, Weaviate, Milvus), a PostgreSQL extension
(`pgvector`), or storing vectors in the application and searching in memory.

## Decision

Embeddings are stored and searched using the **pgvector extension in PostgreSQL** — the same
database instance that holds all relational data. No separate vector datastore is introduced.

- The `vector` extension is installed in the same PostgreSQL instance.
- Embeddings are stored in tables owned by the Rag and Memory domains.
- Each stored embedding records its producing role and model, so a model change does not silently
  invalidate existing vectors.
- Retrieval with scope filtering is applied in the query, bounded by a token budget and paginated.
- Similarity search uses `vector_cosine` or `vector_l2` indexes as appropriate.

## Consequences

**Positive:**

- One database to operate, back up, and secure — no second datastore.
- Vector records and relational records participate in the same transactions, so consistency is
  guaranteed by the database.
- Tenant isolation applies to embeddings as well, since they live in tenant-scoped tables with
  `organization_id` filters.
- A measured scaling problem is the only trigger for reconsidering a dedicated vector store.

**Negative:**

- pgvector performance may not match a dedicated vector database at very large scale. This is
  accepted — the project will not optimise for scale before it has it.
- If retrieval quality or scale outgrows PostgreSQL's vector capabilities, migration to a separate
  store can occur (with an ADR and a measured justification).

## Alternatives considered

- **Dedicated vector database (Pinecone, Weaviate, Milvus, etc.).** Rejected — introduces a second
  datastore to operate, back up, and secure before there is evidence that PostgreSQL's vector
  performance is insufficient. See `docs/architecture/database-strategy.md`, §8.
- **In-memory search.** Rejected — does not persist, does not scale, and loses the benefit of
  database-level tenant scoping and transactional consistency.
- **Storing vectors without indexing.** Rejected — defeats the purpose; similarity search would be
  O(n) per query.

## Related

- Embeddings are produced through the AI Gateway's `embedding` role (ADR-0008).
- Embedding storage is introduced in Phase 8 (RAG).
