# ADR-0015 — Database Migrations Are Forward-Only and Immutable Once Committed

**Status:** Accepted — M0

---

## Context

OMNEXA uses Alembic for database migrations. The migration history is part of the codebase and is
applied from scratch to build a database in every environment. A migration that cannot build a
database from zero is a build failure.

Two policies commonly conflict with forward-only migrations:

1. Developers sometimes want to edit a migration they just wrote but have not yet deployed.
2. Teams sometimes want to roll back a migration to undo a change.

## Decision

**Migrations are forward-only. A committed migration is never edited or deleted.** Once a migration
is committed, the only way to correct it is to add a new migration that fixes or reverses its effect.

Rules:

- Migrations are never run automatically on application start. They are a separate, gated step.
- CI applies every migration to an empty database on every change. A migration set that cannot
  build a database from scratch fails the build.
- Schema changes and data migrations are separate revisions.
- Indexes are created in the same revision as the column they serve.
- Destructive changes are two-step by design: first stop reading and writing the column, then drop
  it in a later revision, with approval.
- Downgrades may be written when meaningful, but **never relied upon as a rollback strategy**.
  Recovery is restore-from-backup plus a corrective forward migration.
- Migration files are immutable once committed — never edited in place.

## Consequences

**Positive:**

- The migration history is an accurate, irreversible record of how the schema evolved.
- Every environment (dev, test, prod) applies the same sequence from zero — no divergent histories.
- Forward-only migrations eliminate the "does this downgrade work?" question.
- The `from zero` CI check catches migrations that depend on state created by a later migration.
- Immutability prevents subtle divergence between environments caused by edited migration files.

**Negative:**

- A bug in a committed migration requires a new migration to fix, rather than editing the original.
  This is acceptable — it is the cost of a reliable, auditable history.
- Rollbacks in production use backup restore, not migration downgrade. This requires the backup and
  restore procedures to be verified independently (Phase 33).

## Alternatives considered

- **Editable migrations before deployment.** Rejected — editing committed migrations creates
  divergent histories across environments and undermines the audit trail.
- **Rely on downgrades for rollback.** Rejected — downgrade logic is code that is rarely tested and
  often breaks. Backup-and-restore plus a corrective forward migration is more reliable.
- **Scribhouse migrations (generate the full schema at once).** Rejected — loses the history of how
  the schema evolved, which is needed for audit and for understanding data lineage.

## Related

- Migration naming convention: `NNNN_<verb>_<subject>` (e.g., `0012_add_message_usage_columns`).
  See `docs/architecture/repository-layout.md`, §5.
