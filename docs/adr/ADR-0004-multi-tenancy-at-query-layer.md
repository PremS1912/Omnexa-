# ADR-0004 — Multi-Tenancy Enforced at the Query Layer

**Status:** Accepted — M0

---

## Context

OMNEXA is a multi-tenant platform. Multiple organisations share a single PostgreSQL instance and
schema. Tenant data must be isolated so that one organisation can never read or modify another
organisation's data through the API.

Tenant isolation cannot rely on client-supplied identifiers — a client can trivially change a
request body or query parameter. It also cannot be enforced purely in application code, because
application-level filtering after a query executes is easy to forget and easy to bypass during
refactoring.

## Decision

Multi-tenancy is a **schema-level property enforced at the query layer**.

1. Every tenant-scoped table carries an `organization_id` column from the day it is created.
2. Every repository method that reads or writes tenant-scoped data **requires** an organisation
   scope as an explicit parameter — it is never a default or an optional argument.
3. Tenant scoping is applied **inside the SQL query** (`WHERE organization_id = ...`), not by
   filtering results afterwards in Python.
4. A lookup by record ID always also filters by the caller's `organization_id`. An identifier
   supplied by the client is never trusted as proof of ownership.
5. Cross-tenant access is covered by dedicated isolation tests for **every** tenant-scoped resource.

The acting organisation is derived from the verified authentication token, never from a request body,
query parameter, or header that the client controls.

## Consequences

**Positive:**

- Tenant isolation is structurally enforced in the data-access layer, not dependent on application
  logic at every call site.
- Cross-tenant access is impossible by construction, not by convention.
- A dedicated isolation test for each resource catches regressions automatically.
- This is fixed before any domain data exists, making it inexpensive to change later if needed.

**Negative:**

- Every tenant-scoped query carries the `organization_id` filter, adding a small amount of
  boilerplate to repository methods.
- New tenant-scoped tables must remember to include the column — this is enforced by code review
  and the database conventions, not by the database itself.

## Alternatives considered

- **Separate schema per tenant.** Rejected — operational overhead and migration complexity are
  disproportionate at the current scale.
- **Application-level filtering after query.** Rejected — fragile, easy to forget, and a
  well-known source of cross-tenant data leaks.
- **Separate database per tenant.** Deferred — only reconsidered if a measured need arises.
