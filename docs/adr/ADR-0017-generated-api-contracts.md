# ADR-0017 — API Contracts and Client Types Are Generated; CI Fails on Drift

**Status:** Accepted — M0

---

## Context

The OMNEXA frontend (Next.js) consumes the API through a typed TypeScript client. If the API
contract and the frontend client are maintained separately — one by hand in the backend, one by
hand in the frontend — they drift. Fields are added to the API but not the client, types change
silently, and the frontend and backend disagree at runtime in production.

The OpenAPI document describes the contract, and `openapi-typescript` can generate TypeScript types
from it. But generation only helps if it is enforced.

## Decision

The **OpenAPI document is generated from the code**, not maintained by hand. The TypeScript client
in `packages/contracts` is **generated from that document** and committed to the repository.

- The OpenAPI document is generated from the FastAPI application at build time.
- The TypeScript types in `packages/contracts` are generated from the OpenAPI document.
- Both the generated document and the generated types are committed to the repository.
- **CI fails on drift**: if the contract changes without the client being regenerated, the build
  breaks. The committed generated types are the diff that reviewers see.
- The contract is the artifact used for review — a change to request or response shape is reviewed
  as a contract change, not as an implementation detail.

## Consequences

**Positive:**

- The frontend cannot drift from the backend — a type mismatch is a build failure, not a runtime
  error in production.
- Reviewers see exactly which endpoints and fields changed in the committed contract diff.
- The frontend can be built and type-checked against generated types with zero hand-maintained
  duplication.
- The OpenAPI document is always accurate — it is derived from the code, not the reverse.

**Negative:**

- Generated files in `packages/contracts` must be committed (they are not installed as a package),
  adding commits to the diff. This is the intended trade-off — visibility of type changes.
- Regeneration must be part of the development workflow; forgetting to regenerate is a CI failure,
  not a silent drift.

## Alternatives considered

- **Hand-maintained TypeScript types mirrored from the API.** Rejected — drift is inevitable and
  undetectable without runtime testing of every endpoint.
- **Frontend fetches the OpenAPI document at build time only.** Rejected — the contract must be
  committed so that drift is caught in CI without a running backend.
- **GraphQL code generation.** Rejected — the project uses REST/OpenAPI (ADR-0006); code generation
  is tied to that choice.
