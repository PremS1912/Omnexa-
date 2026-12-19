# Migration safety rules

Existing migrations (0001-0025) are history: do not edit them. The notes
below apply to every new migration and to operating the existing chain.

## Indexes on populated tables

Plain `CREATE INDEX` takes a write lock for the whole build. On any
table that may already hold production rows, create indexes
concurrently instead:

```python
def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.create_index("ix_...", "table", ["col"], postgresql_concurrently=True)
```

`CREATE INDEX CONCURRENTLY` cannot run inside a transaction, hence the
autocommit block. If it fails it can leave an INVALID index behind:
check `pg_index.indisvalid`, drop the invalid index, and retry.

## Downgrades

Several historical downgrades drop tables/columns and are destructive
and untested against populated data. Treat `alembic downgrade` as a
data-loss operation:

- Never run a downgrade against production without a fresh backup
  (see docs/operations/backup-restore-runbook.md) and a restore test.
- New migrations must either implement a data-preserving downgrade or
  raise `NotImplementedError` with a message explaining why downgrade
  is unsafe, instead of silently dropping data.
- Migration 0025 (pgvector column) is one-way in practice: its
  downgrade drops only the `embedding_vector` column and keeps the
  JSONB embeddings, so retrieval keeps working, but re-upgrading
  requires re-indexing to repopulate vectors.

## Other rules

- Do not mix schema and large data backfills in one migration; backfill
  in bounded batches in a separate step so locks stay short.
- CI migrates an empty database only; a migration that works empty can
  still fail or lock on populated data. Review cast/lock behaviour by
  hand for every new migration touching existing tables.
