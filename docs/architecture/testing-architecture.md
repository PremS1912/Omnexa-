# Testing Architecture

**Status:** M0 — governance. The test harness is built in M2. The rules below bind every phase from
now on.

---

## 1. Why testing is architectural

OMNEXA has non-deterministic dependencies (models), expensive external calls (providers, integrations,
crawls), security-critical boundaries (tenancy, tools, sandboxing) and heavily computed outputs
(scoring, ranking).

None of that is testable by accident. The design decisions that make it testable — provider
abstraction, no hidden state, deterministic scoring, repositories that take scope — are architectural,
and they are made now so tests are possible later.

---

## 2. Test layers

| Layer | Scope | Tooling | External dependencies |
|---|---|---|---|
| **Unit** | Pure logic: services, scoring, validation, mapping | pytest | None |
| **Integration** | Repositories, migrations, constraints, tenancy, units of work | pytest + real PostgreSQL | Database only |
| **API** | Endpoints: success, validation, auth, not-found, forbidden, conflict | httpx against the real app | Database |
| **Domain contract** | Every implementation of a shared interface behaves identically | pytest, parametrised over implementations | Fakes |
| **Frontend unit / component** | Components, hooks, form validation, error states | Vitest + Testing Library | None |
| **End-to-end** | Full stack through a real browser | Playwright | Full stack, fake provider |
| **Live provider** | Real provider behaviour | quarantined suite | Network, cost-capped, manual |

---

## 3. Determinism rules

1. **No test requires network access** except the quarantined live-provider suite.
2. **AI providers are replaced by a deterministic fake** in the default suite (ADR-0008).
3. **A fake is a first-class component**, not a throwaway mock. It implements the full provider
   interface and is versioned with it.
4. **Time is injected**, never read directly from the system clock in testable code.
5. **Randomness is seeded or injected**, never ambient.
6. **Scoring and ranking are deterministic**: identical inputs produce identical output, so
   assertions are exact rather than approximate.
7. **No test depends on execution order** or on state left by another test.
8. **No sleeps for synchronisation.** Wait on a condition, not on a duration.

---

## 4. Database in tests

Testing against SQLite is prohibited (ADR-0005). Dialect differences hide exactly the defects that
matter — constraint behaviour, JSON operators, `timestamptz`, vector similarity, locking.

| Rule | Detail |
|---|---|
| Engine | The same PostgreSQL major version as development and production |
| Provisioning | A disposable instance per test session |
| Isolation | Transaction rollback per test, or a clean schema per test |
| Migrations | The suite runs migrations from zero, so migration integrity is tested by running tests |
| Seed data | Scripted and versioned, never applied by hand |
| Teardown | Nothing survives the run |

---

## 5. Coverage that is mandatory

Coverage percentage is a weak signal. The following categories are **required**, regardless of
percentage:

| Category | Required coverage |
|---|---|
| **Tenancy** | Every tenant-scoped resource has a test proving cross-organisation access is impossible |
| **Authentication** | Login success and failure, token expiry, refresh rotation, refresh reuse detection, revocation |
| **Authorization** | Every permission check has a denial test, not only an allowance test |
| **Risk gating** | `destructive` and `external` actions cannot execute without approval |
| **Error mapping** | Every provider error class maps to the correct gateway error |
| **Validation** | Every endpoint rejects malformed, oversized and unknown-field input |
| **Deletion** | Deleting a source removes derived data (embeddings, memory, chunks) |
| **Injection** | Retrieved content containing instructions cannot change behaviour, permissions or scope |
| **Sandbox** | User code cannot reach the network, host filesystem or another process |
| **Budgets** | Each agent budget ends a run in the correct terminal state |
| **Migrations** | A migration set builds a database from zero |

---

## 6. Test structure and naming

- Tests live inside the app they test: `apps/api/tests`, `apps/web/tests`.
- Python test files are named `test_<subject>.py`; TypeScript test files are `<Subject>.test.tsx`.
- Test names state the behaviour and the condition:
  `test_creates_conversation_when_user_is_authenticated`,
  `test_returns_404_when_conversation_belongs_to_another_organisation`.
- A test file mirrors the module it tests, one file per module.
- Fixtures are shared through explicit fixture modules, not imported implicitly.
- A test asserts **the thing the code is responsible for**, not the shape of an internal call.

---

## 7. What to test, and what not to

| Test | Do not test |
|---|---|
| Business rules and branches | Framework internals |
| Boundary and failure conditions | Trivial getters and setters |
| Tenancy and permission enforcement | Private implementation details |
| Data transformations and scoring | Third-party library behaviour |
| Contract conformance of adapters | Exact log strings |
| Migration and constraint behaviour | That a mock was called a specific number of times |

A test that must change every time the implementation is refactored is testing the wrong thing.

---

## 8. Regression discipline

1. **Every bug fix adds a regression test first.** The test fails before the fix and passes after.
2. **A test is never deleted to make a suite pass.** If a test is wrong, fix the test and say why; if
   the behaviour changed deliberately, update both the test and the documentation.
3. **Never silence a failure.** A skipped or xfailed test is a decision that must be recorded with a
   reason and a follow-up.
4. **A red suite blocks the phase.** It is never reported as a footnote or deferred.

---

## 9. Security testing

Security cases are not a separate "later" suite; they are written with the feature.

Required adversarial categories:

- Cross-tenant access attempts on every tenant-scoped resource
- Malformed, oversized and unexpected-type input to every endpoint
- Prompt-injection payloads in retrieved content, documents, tool results and webhooks
- SSRF payloads against every outbound fetch path
- Credential leakage checks: assert secrets do not appear in logs, errors or audit records
- Sandbox escape attempts against the execution runtime
- Approval bypass attempts against gated tools
- Webhook signature and replay attacks

---

## 10. Frontend testing

| Concern | Rule |
|---|---|
| Component tests | Behaviour and states: loading, empty, error, populated, disabled |
| Form validation | Client validation matches the contract, and server rejection is handled visibly |
| Error handling | Every API error code the component can receive has a defined behaviour |
| Accessibility | Keyboard navigation and labels are verified for interactive components |
| End-to-end | One Playwright journey covers the primary flow end to end |
| Visual verification | Not a substitute for looking at the page; responsive views are checked manually |

---

## 11. Cost and speed

- **The default suite is free to run.** Provider calls are faked.
- **Live-provider tests are quarantined**, manually triggered, budget-capped and never part of the
  default run.
- **The suite stays fast enough to run on every change.** A test that is slow because it sleeps is a
  test that needs fixing.
- **Parallelism is safe** because tests do not share state.

---

## 12. Continuous integration

From M1, every change runs: lint, format check, type check, full test suite, migration-from-zero,
secret scan and container build. A known-exploitable dependency advisory blocks the build.

**Rule:** CI passing is necessary but not sufficient. A phase is done when its behaviour is verified at
runtime, not only when CI is green.

---

## 13. What this document does not cover

- Day-to-day test writing rules → [../development/testing-standards.md](../development/testing-standards.md)
- Provider fakes and gateway contract tests → [ai-gateway.md](ai-gateway.md), §12
- Tool and agent test cases → [agents-and-tools.md](agents-and-tools.md), §12
- Security test categories in context → [security-architecture.md](security-architecture.md)
- CI pipeline definition → [deployment-architecture.md](deployment-architecture.md)
