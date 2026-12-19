# Memory Architecture

**Status:** Phase 9 core implemented 19 December 2026 (explicit-write slice).

Implemented: one `memory_records` table scoped by organisation **and** user;
explicit writes only (no implicit/model/document memorisation — there is no
such `source`); kinds (`fact`/`preference`/`decision`/`note`/`summary`);
provenance (`source` + optional `source_ref`); confidence; optional expiry
(expired records are invisible to every read); user-visible list/get/patch,
idempotent hard delete; keyword search ranked by matched terms; and
`MemoryService.recall_for_context(org, user, query, limit)` with scope-first
filtering and a bounded limit for context assembly.

Not yet implemented (honest limits): semantic/vector retrieval (no embeddings
are stored), conversation compaction, project/agent-scoped layers, automatic
distillation (off by design), export, and purge scheduling for expired rows.
The design below remains the target for those layers.

---

## 1. Purpose

Memory is what lets OMNEXA carry context forward: the current conversation, the project it belongs
to, what the user prefers, and what the platform has learned that is worth recalling later.

Memory is also the fastest way to build a system that is creepy, wrong and expensive. It stores
user data indefinitely, it retrieves the wrong thing at the wrong time, and it cross-contaminates
tenants if scoping is a filter applied at the end rather than the beginning.

The design below resolves those risks by making **scope, lifecycle and deletion explicit for every
layer**.

---

## 2. Memory layers

Each layer has a distinct scope, owner, storage and retention. They are not interchangeable.

| Layer | Scope | What it holds | Storage | Retention |
|---|---|---|---|---|
| **Working context** | One request | The assembled prompt for this call | In memory only | Discarded at request end |
| **Conversation memory** | One conversation | Messages plus rolling summaries | Relational | Until the conversation is deleted |
| **Project memory** | One project | Facts, decisions and documents attached to a project | Relational | Until the project is deleted |
| **User preferences** | One user | Explicit settings and stated preferences | Structured key/value | Until changed or the user is deleted |
| **Long-term semantic memory** | User or organisation | Distilled, reusable facts retrieved by meaning | Vector plus metadata | Policy-driven, user-visible, expirable |
| **Task / workflow memory** | One run | Intermediate state of a long-running run | Relational | Run lifetime plus a bounded audit window |
| **Agent memory** | One agent definition | Facts scoped to that agent within an organisation | Scoped records | Explicit |

**Rule:** a fact belongs to exactly one layer. When it seems to belong to two, the layer with the
narrower scope wins, because narrower scope is easier to delete and harder to leak.

---

## 3. Write policy

**Nothing is written to long-term memory implicitly.**

| Trigger | Behaviour |
|---|---|
| Explicit user action ("remember this") | Written, attributed to the user, immediately visible |
| Stated preference in conversation | Candidate only. Surfaced to the user before it is stored |
| Automatic distillation from a conversation | **Off by default.** Enabled per organisation as a reviewable policy |
| Derived from a retrieved document | Never. Documents are retrieved, not memorised |
| Derived from model output | Never. Model output is not a source of truth about the user |
| Derived from agent reasoning | Only as task state, never as long-term memory |

Every written record carries:

| Field | Purpose |
|---|---|
| `source` | Conversation, explicit user action, or a named policy |
| `scope` | User, project, organisation, agent |
| `confidence` | How certain the platform is that this is a real, stable fact |
| `created_at` / `expires_at` | Lifetime |
| `provenance` | The message or document it came from |

A record without provenance cannot be evaluated, corrected or trusted, so provenance is mandatory.

---

## 4. Retrieval policy

Retrieval is **scope-first, rank-second**.

```
1. Resolve the acting scope     organisation · user · project · agent
2. Filter by scope in the query  never in application code after the fact
3. Apply lifecycle filters       not expired, not deleted, confidence above a floor
4. Rank by relevance             semantic similarity plus recency and confidence
5. Bound the result              a small, configured maximum number of items
6. Label and delimit             every injected item is labelled with its source
```

**Rules:**

1. **A memory from another organisation can never be retrieved.** This is enforced by the query, and
   covered by a dedicated test for every layer.
2. **Relevance alone never justifies injecting memory.** Scope and lifecycle filters come first.
3. **Personal memory is never injected into an organisation-scoped context** unless the user is the
   acting user in that context.
4. **Injected memory is treated as semi-trusted data**, labelled with its source and provenance, and
   never promoted to instruction (ADR-0010).
5. **Retrieval is bounded.** Injecting everything that matches is a cost and quality failure, not
   thoroughness.
6. **Retrieval is recorded.** Which records were injected into which request is reconstructible from
   the audit trail.

---

## 5. Conversation compaction

Long conversations do not fit in a context window, and naively truncating them loses the beginning —
usually the part that established what the user actually wants.

- **Compaction is a distinct service**, not something the chat engine does inline. It is testable and
  replaceable.
- **Compaction produces a summary record** linked to the conversation, with the message range it
  covers. Summaries are visible to the user, not hidden.
- **Original messages are never deleted by compaction.** Summarisation reduces what is sent to a
  model; it does not alter the stored conversation.
- **Compaction is bounded and reversible in effect**: if a summary is wrong, the underlying messages
  still exist.
- **Compaction uses the `fast` role** unless a higher-quality summary is configured.

---

## 6. Lifecycle and deletion

| Operation | Behaviour |
|---|---|
| Delete a conversation | Messages, summaries and memory derived from that conversation are removed |
| Delete a project | Project memory and project-scoped links are removed |
| Delete a user | All user-scoped memory, preferences and derived embeddings are removed |
| Delete an organisation | All organisation-scoped data is removed per the retention policy |
| Expire a memory record | Removed from retrieval at expiry, then purged on schedule |
| Disable automatic distillation | Stops new automatic writes. Existing records remain visible and deletable |

**Rules:**

1. **Deletion is user-triggerable and complete.** A "deleted" record that still influences retrieval is
   a lie.
2. **Derived data is deleted with its source.** Embeddings and summaries derived from deleted content
   are deleted in the same operation.
3. **Deletion is audited**, but the audit record does not itself retain the deleted content.
4. **Deletion is idempotent.** Deleting twice is not an error.
5. **Retention defaults are documented and conservative.** Nothing is kept forever because nobody
   decided otherwise.

---

## 7. Privacy controls

Memory stores what a user told the platform. It is therefore subject to user control, not platform
convenience.

| Control | Behaviour |
|---|---|
| View | The user can see every stored memory record in their scope, with its source |
| Correct | The user can edit a stored record; the correction replaces the record |
| Delete | The user can delete any record immediately |
| Scope | The user can choose whether a fact is personal, project-scoped or organisation-scoped |
| Opt out | Automatic distillation can be disabled per user or per organisation |
| Export | The user can export their memory records |
| Transparency | Every injected memory is labelled in the interface, not silently applied |

**Rules:** no hidden memory, no memory the user cannot see or delete, and no memory used for a purpose
beyond answering within its declared scope.

---

## 8. Storage shape

Memory records share one shape regardless of layer, so retrieval, deletion and audit work uniformly:

| Field | Purpose |
|---|---|
| `id` | UUIDv7 identifier |
| `organization_id` | Tenancy boundary (ADR-0004) |
| `scope_type` / `scope_id` | Which layer and which specific scope instance |
| `content` | The memory itself |
| `embedding` | Vector for semantic layers (`pgvector`, same database — ADR-0009) |
| `embedding_model` | Which role and model produced the vector, so a model change is detectable |
| `source` | Where it came from |
| `provenance` | The specific message or document |
| `confidence` | Reliability of the fact |
| `created_at` / `updated_at` / `expires_at` | Lifecycle |
| `deleted_at` | Soft deletion where recovery is offered |

Embedding dimensions differ between models. A stored embedding records **which model produced it**, so
changing the embedding model is a deliberate, detectable migration rather than a silent inaccuracy.

---

## 9. What memory is not

- **Not a document store.** Documents belong to the file and RAG domains; memory may reference them.
- **Not a log.** Conversation history is a log; memory is a distillation with provenance.
- **Not a cache.** A cache is disposable. Memory is a durable statement about the user and must be
  maintainable.
- **Not training data.** Memory is never used to fine-tune a model without an explicit, separate,
  approved decision. Production memory is never used to train anything automatically.
- **Not a global profile.** Memory is scoped. There is no cross-organisation memory about any person.

---

## 10. Testing

| Level | What is verified |
|---|---|
| Write policy | No implicit writes; every record has provenance; candidates require user confirmation |
| Scope isolation | A record in one organisation is unreachable from another, in every layer |
| Lifecycle | Expiry removes a record from retrieval; purge removes it from storage |
| Deletion | Deleting a source removes derived records and embeddings |
| Retrieval bounds | Result count is capped; filters are applied before ranking |
| Compaction | Summaries are accurate to their source range; original messages survive |
| Injection resistance | Stored content containing instructions cannot alter behaviour or permissions |
| User controls | Every record is viewable, editable, exportable and deletable by its owner |

---

## 11. What this document does not cover

- Chunking, embedding and retrieval mechanics over documents → [rag.md](rag.md)
- Conversation and message storage → Phase 4 implementation
- Model roles and embedding adapters → [ai-gateway.md](ai-gateway.md)
- Tenancy enforcement in queries → [database-strategy.md](database-strategy.md), §4
- Retention in deployment terms → [deployment-architecture.md](deployment-architecture.md)
