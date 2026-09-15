# Database Conventions

**Status:** M0 — governance. PostgreSQL and migrations arrive in M2. These conventions bind every model,
query and migration from then on. The architectural rationale is in
[`../architecture/database-strategy.md`](../architecture/database-strategy.md).

---

## 1. Non-negotiables

These four rules prevent the majority of long-term database problems. They are not negotiable.

| Rule | Reason |
|---|---|
| **Every tenant-scoped table carries `organization_id`** | Retrofitting tenancy later is the most expensive change available |
| **Every tenant-scoped query filters by organisation in the query** | Filtering in application code after the fact is a leak waiting to happen |
| **Migrations are forward-only; a committed migration is immutable** | Editing a shipped migration makes environments diverge silently |
| **No `SELECT *`** | A schema change silently alters response shapes |

---

## 2. Naming

| Artefact | Convention | Example |
|---|---|---|
| Table | `snake_case`, plural, owned by one domain | `conversations`, `agent_runs` |
| Primary key | `id` | `id` |
| Foreign key | `<singular_referenced_table>_id` | `conversation_id`, `organization_id` |
| Timestamp | `<verb>_at` | `created_at`, `deleted_at`, `expires_at` |
| Boolean | `is_` / `has_` / `can_` prefix | `is_archived`, `has_embedding` |
| Count | `<noun>_count` | `message_count` |
| Enum column | Noun describing the value | `status`, `risk_class` |
| Join table | Both tables, alphabetical | `project_members` |
| Index | `ix_<table>_<columns>` | `ix_messages_conversation_id` |
| Unique constraint | `uq_<table>_<columns>` | `uq_users_email` |
| Check constraint | `ck_<table>_<condition>` | `ck_messages_role_valid` |
| Migration file | `NNNN_<verb>_<subject>` | `0012_add_message_usage_columns` |

**Rules:** no abbreviations (`organization_id`, never `org_id`); no type prefixes (`tbl_`, `str_`); no
reserved words; name the relationship, not the type.

---

## 3. Columns

| Column | Type | Rule |
|---|---|---|
| `id` | `uuid` | UUIDv7, generated application-side (ADR-0003) |
| `organization_id` | `uuid` | Present on every tenant-scoped table; indexed |
| `created_at` | `timestamptz` | Defaulted at the database, UTC |
| `updated_at` | `timestamptz` | Maintained on update |
| `deleted_at` | `timestamptz`, nullable | Only where user-visible recovery is a real requirement |
| Booleans | `boolean` | `NOT NULL` with an explicit default |
| Enumerations | `text` with a `CHECK`, or a reference table | Never a bare string with unstated values |
| Money | `numeric` plus a currency column | Never floating point |
| Counts | Integer type sized to the realistic maximum | — |
| JSON | JSON type | Only for genuinely schemaless payloads, never as a substitute for columns |
| Content | Never stored | Blobs are content-addressed and referenced by key (ADR-0012) |

**Rules:**

- **`NOT NULL` unless null carries a real, documented meaning.**
- **Every column has an explicit default** where a value is required at insert.
- **Units are in the column name** where a value could be misread: `timeout_seconds`, `size_bytes`.
- **No column stores a serialised object** when its fields are queried individually.

---

## 4. Keys and constraints

| Rule | Detail |
|---|---|
| Primary key | `id`, `uuid`, UUIDv7, application-generated |
| Foreign keys | Declared explicitly, with a deliberate `ON DELETE` (`CASCADE` for a child that cannot exist alone, `RESTRICT` where deletion must be intentional) |
| **Foreign keys are indexed** | Every foreign key column has an index |
| Natural keys | Unique constraints, not primary keys — an email is unique but is not a user's identity |
| Business invariants | Backed by unique constraints or checks, never left to a read-then-write check that races |
| Indexes | Created in the same migration as the column they serve |
| Partial indexes | Used deliberately where a query targets a subset, and named explicitly |
| No redundant indexes | Two indexes with the same leading columns are one index |

---

## 5. Multi-tenancy

```
every table that holds tenant data
  ├─ organization_id uuid NOT NULL
  ├─ INDEX (organization_id)
  └─ every query filters by it — in the query, never after it
```

| Rule | Detail |
|---|---|
| Scope is a required parameter | A repository method that reads tenant data takes an organisation scope; it is never optional and never defaulted |
| Scope is filtered in SQL | Never by filtering a result set in Python or TypeScript |
| A client-supplied id is never proof of ownership | Every lookup by id also filters by the caller's organisation |
| Composite indexes lead with `organization_id` | So tenant-scoped queries use the index efficiently |
| Cross-tenant access returns not-found | `404`, never `403` |
| Isolation is tested per resource | Every tenant-scoped resource has a dedicated isolation test |

---

## 6. Migrations

| Rule | Detail |
|---|---|
| Tool | Alembic, configured per application |
| Direction | **Forward-only.** A committed migration is never edited (ADR-0015) |
| Granularity | One logical change per revision |
| Naming | `NNNN_<verb>_<subject>` |
| From zero | CI applies every migration to an empty database on every change |
| Schema and data | Separate revisions |
| Indexes | Same revision as the column |
| Boot | **Never** run automatically on application start — migrations are a separate, gated step |
| Destructive changes | Two steps: stop reading and writing the column, then drop it in a later revision, with approval |
| Downgrade | Written where meaningful, never relied on as a rollback strategy |

**Rule:** a migration that cannot build a database from scratch is a build failure, not a note.

---

## 7. Queries

| Rule | Detail |
|---|---|
| Location | Data access lives in a domain's `repository.py`; nothing outside the domain queries its tables |
| Columns | Listed explicitly — no `SELECT *` |
| N+1 | Relationships needed by the caller are loaded deliberately, in one round trip |
| Bounds | Every list query is bounded; pagination is cursor-based with a server-enforced maximum |
| Transactions | Begin and commit at the service boundary, never inside a repository method |
| Long work | Never runs inside a request transaction |
| Scans | A sequential scan on a growing table is a bug — a missing index |
| Raw SQL | Permitted only for a measured hot path, and it lives in the repository that owns the table |

---

## 8. Concurrency and integrity

| Concern | Approach |
|---|---|
| Concurrent updates | Optimistic concurrency with a version column where two writers can realistically collide |
| Duplicate creation | Unique constraints, never a read-then-write check |
| Repeated external operations | A unique key on the idempotency identifier |
| Scheduled jobs | An advisory lock so a job never runs twice concurrently |
| Multi-row updates | Acquire locks in a consistent order, defined by the owning domain |
| Deletion | Referential behaviour declared explicitly, never inherited from a default |

---

## 9. Performance

- **Indexes are added with the query that needs them**, not speculatively.
- **An index exists because a query uses it.** An unused index costs writes and buys nothing.
- **Query plans are checked for new heavy queries**, not assumed.
- **Caching is not a first resort.** A slow query is fixed by an index or a better query.
- **Aggregations over large tables are bounded** and, if extended, belong in a job rather than a request.
- **Table growth is monitored** where a table is append-only and high volume, with partitioning planned
  before it becomes urgent.

---

## 10. Data handling

| Rule | Detail |
|---|---|
| Retention | Explicit per data class, documented and enforced |
| Deletion | Removes primary and derived data — including embeddings and memory records derived from it |
| Soft delete | Only where user-visible recovery is a real requirement |
| Credentials | Never stored in plaintext; encrypted with keys held outside the database (ADR-0011) |
| Audit records | Immutable, never user-editable, retention-driven |
| Development and test data | Synthetic only. Production data never enters a development or test environment |
| Test database | A real PostgreSQL instance, never SQLite (ADR-0005) |

---

## 11. Model definitions

| Rule | Detail |
|---|---|
| Ownership | One domain owns each table; `models.py` is imported only inside that domain |
| Base class | A shared declarative base provides `id`, `created_at` and `updated_at` |
| Tenant mixing | Tenant-scoped models share a mixin that adds `organization_id` |
| Relationships | Declared explicitly; lazy loading that triggers hidden queries is avoided |
| Timestamps | Timezone-aware UTC, never naive |
| Enums | Represented as constrained strings, mapped to domain enums in code |
| No business logic in models | Models describe structure; behaviour lives in services |

---

## 12. The short version

1. **`organization_id` on every tenant-scoped table, filtered in the query.**
2. **UUIDv7 primary keys; `timestamptz` UTC timestamps.**
3. **Index every foreign key; add indexes with the query that needs them.**
4. **No `SELECT *`; no unbounded lists; no N+1.**
5. **Forward-only migrations; a committed migration is immutable.**
6. **Never store credentials in plaintext; never store blobs in the database.**

---

## 13. What this document does not cover

- Storage strategy and evolution path → [`../architecture/database-strategy.md`](../architecture/database-strategy.md)
- Naming tables for other artefact types → [naming-conventions.md](naming-conventions.md)
- Where models and repositories live → [directory-conventions.md](directory-conventions.md)
- Embedding and retrieval design → [`../architecture/rag.md`](../architecture/rag.md)
