# ADR-0005 — PostgreSQL as the Single Database in All Environments

**Status:** Accepted — M0

---

## Context

OMNEXA needs a relational database with ACID transactions, a mature migration story, and — later —
vector search support for embeddings. Development, testing, and production must all use the same
database engine so that dialect-specific behaviour is caught immediately rather than surfacing in
production.

A common practice in some projects is to use SQLite for tests (fast, no external dependency) and
PostgreSQL for production. This creates a dangerous gap: queries, constraints, and type-coercion
behaviour differ between the two engines, so tests pass against SQLite while real bugs ship to
PostgreSQL.

## Decision

PostgreSQL is the **only** database engine used in all environments — development, test, and
production. SQLite is never used as a substitute, including in tests.

- Tests run against a real PostgreSQL instance provisioned per test session (via testcontainers or
  an equivalent mechanism).
- Seed data is scripted and version-controlled, never applied by hand.
- Test databases are torn down after the run; no test leaves state behind for another test to
  depend on.
- The same PostgreSQL major version is used across development, test, and production.

## Consequences

**Positive:**

- Tests exercise the exact SQL dialect, constraint behaviour, and type semantics of production.
- No "works in tests, fails in production" class of bugs caused by dialect differences.
- CI has high fidelity: what passes CI is what ships.
- pgvector and other PostgreSQL-specific extensions are available in tests as well as production.

**Negative:**

- Tests require a running PostgreSQL instance, adding setup time compared to SQLite.
- Test isolation must be managed at the database level (separate test database or transaction
  rollback), rather than relying on an in-memory engine.

## Alternatives considered

- **SQLite for tests, PostgreSQL for production.** Rejected — dialect differences hide real defects
  and produce false confidence. The cost of a SQLite-compatible query that fails on PostgreSQL in
  production is far higher than the cost of provisioning PostgreSQL in tests.
- **MySQL or MariaDB.** Rejected — existing architecture documents already standardise on
  PostgreSQL, and pgvector integration is a requirement.
- **Separate databases with no cross-engine testing.** Rejected — violates the principle that the
  only difference between test and production should be data scale, not engine.
