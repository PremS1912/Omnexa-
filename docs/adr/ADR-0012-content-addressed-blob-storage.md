# ADR-0012 — Content-Addressed Blob Storage Outside the Database

**Status:** Accepted — M0

---

## Context

OMNEXA stores user-uploaded files (documents, images, data files) and generates derived artifacts.
Storing binary blobs directly in PostgreSQL is possible but is an anti-pattern: databases grow large,
backups become slow, and blob access patterns differ from relational access.

Files must be:

1. Stored outside the database.
2. Referenceable by a stable key.
3. Deduplicated — identical content should not be stored twice.
4. Verifiable — a corruption or tampering should be detectable.

## Decision

**File blobs are stored content-addressed, outside the database.** The database stores only the
content-addressed key (a hash of the file content), never the blob itself.

- The blob store is an external system (object storage such as S3, or a local filesystem-backed store
  in development).
- The storage key is derived from the content hash (e.g., SHA-256 of the file), so identical content
  is stored only once.
- The database records the hash as the reference; if the blob is missing or corrupt, the hash
  mismatch is detectable.
- Filename, MIME type, and size are validated before storage (see `docs/architecture/security-architecture.md`,
  §10 and `docs/architecture/api-strategy.md`, §6).
- Deletion of a user's content removes the primary record and, through garbage collection of
  content-addressed blobs, the derived data.

## Consequences

**Positive:**

- The database stays small and focused on relational data.
- Deduplication is free — identical uploads share one blob.
- Content-addressing provides integrity verification: a hash mismatch reveals corruption or
  tampering.
- The blob store is independently scalable — object storage, CDN delivery, and lifecycle policies
  apply to artifacts without touching the database.
- Backups of the database do not include large binaries.

**Negative:**

- The blob store is a separate dependency to operate and back up.
- A missing blob (e.g., store failure, premature cleanup) is detectable via hash mismatch but must
  be handled by the application (return a clear error rather than silently serving stale data).
- Garbage collection of unreferenced blobs must be implemented and is a phased concern.

## Alternatives considered

- **Store blobs in PostgreSQL as `bytea`.** Rejected — bloats the database, slows backups, and
  provides no deduplication or integrity benefit.
- **Store blobs by assigned filename or UUID.** Rejected — does not provide deduplication or
  integrity verification, and filename-based paths can introduce path-traversal risks.
- **Store blobs in the application's local filesystem only.** Rejected for production — no
  redundancy, no scalability. A local store is acceptable only in development and behind an
  abstraction that can swap to S3-compatible object storage.
