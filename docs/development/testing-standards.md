# Testing Standards

**Status:** M0 — governance. These standards bind every phase from M2 onward. The architectural
rationale is in [`../architecture/testing-architecture.md`](../architecture/testing-architecture.md).

---

## 1. The rule

A phase is not done when the code is written. It is done when the behaviour has been **observed**, and
tests are the durable form of that observation.

A red or skipped test blocks a phase. It is never reported as a footnote, deferred, or deleted to make
the suite pass.

---

## 2. What every change requires

| Change | Tests required |
|---|---|
| New behaviour | Unit tests for the logic, plus an integration or API test proving it is reachable |
| Bug fix | A regression test that fails before the fix and passes after |
| New endpoint | Success, validation failure, unauthenticated, unauthorised, not-found |
| New tenant-scoped resource | A test proving another organisation cannot read or write it |
| New permission check | A denial test, not only an allowance test |
| Provider adapter | The shared adapter contract suite |
| Migration | Applying it from zero on a fresh database |
| Scoring or ranking | A determinism test: identical inputs, identical output |
| New tool or action | Schema validation, risk gating, approval enforcement, audit emission |
| Deletion path | A test that derived data is removed too |
| New external fetch | An SSRF payload test |

---

## 3. Test categories

| Category | What it covers | Dependencies |
|---|---|---|
| **Unit** | Pure logic: services, validation, mapping, scoring | None |
| **Integration** | Repositories, constraints, tenancy, units of work | Real PostgreSQL |
| **API** | Endpoint behaviour and error shapes | Database |
| **Contract** | Every implementation of a shared interface behaves identically | Fakes |
| **Security** | The adversarial categories in §7 | Database and fakes |
| **Frontend component** | States, interaction, validation, error handling | None |
| **End-to-end** | A real browser journey through the full stack | Full stack, fake provider |

A test belongs to the lowest category that can prove the behaviour. A unit test is better than an API
test when the logic is pure.

---

## 4. Determinism

Non-deterministic tests are worse than no tests: they train everyone to re-run until green.

| Rule | Detail |
|---|---|
| No network | Except the quarantined live-provider suite |
| Providers are faked | A deterministic fake implements the full provider interface |
| Time is injected | No direct system-clock reads in testable code |
| Randomness is seeded or injected | Never ambient |
| No sleeps for synchronisation | Wait on a condition, not a duration |
| No execution-order dependence | No test depends on state left by another |
| Exact assertions where output is deterministic | Scoring and ranking assert exact values, not "roughly" |

---

## 5. Database in tests

Testing against SQLite is prohibited (ADR-0005). Every dialect difference it hides — constraint
behaviour, JSON operators, `timestamptz`, vector similarity, locking — is a class of bug that reaches
production undetected.

| Rule | Detail |
|---|---|
| Engine | The same PostgreSQL major version as development and production |
| Provisioning | A disposable instance per test session |
| Isolation | Rollback per test, or a clean schema |
| Migrations | The suite applies them from zero, so migration integrity is tested by running tests |
| Seed data | Scripted and versioned, never applied by hand |
| Teardown | Nothing survives the run |

---

## 6. Writing a test

### 6.1 Structure

```
arrange   the smallest state that makes the behaviour possible
act       the one thing under test
assert    the outcome the code is responsible for
```

### 6.2 Naming

Test names state **behaviour plus condition**:

```python
def test_returns_404_when_conversation_belongs_to_another_organisation(): ...
def test_rejects_upload_when_declared_type_does_not_match_content(): ...
def test_ends_run_with_budget_exhausted_when_step_limit_is_reached(): ...
```

A name like `test_conversation` states nothing and will be deleted by the next person who touches it.

### 6.3 Fixtures

- Shared fixtures live in explicit fixture modules and are requested by name.
- A fixture does not hide the state it creates; a reader can see what exists.
- No fixture reaches into another domain's tables to set up state.
- Factories are used for repeated construction, not copy-pasted dictionaries.

---

## 7. Adversarial tests are required, not optional

Every phase writes these alongside its features.

| Category | Example cases |
|---|---|
| **Tenancy** | Another organisation's identifier on every read, write, update and delete path |
| **Authentication** | Missing token, expired token, malformed token, revoked refresh, reused refresh |
| **Authorization** | Every permission check exercised by a caller who lacks it |
| **Input validation** | Wrong type, missing field, unknown field, oversized string, oversized array, oversized body |
| **Prompt injection** | Instructions embedded in retrieved documents, tool results, web content, webhook payloads |
| **SSRF** | Loopback, private, link-local, metadata and rebinding targets against every outbound fetch |
| **Secrets** | Assert an integration credential never appears in a log, an error, an audit record or a model prompt |
| **Sandbox** | Network access, host filesystem access, process spawning, resource exhaustion |
| **Approval bypass** | A destructive or external action attempted without approval |
| **Webhooks** | Bad signature, replayed timestamp, duplicated event, malformed body |

**Rule:** a security case is written when the feature is written. A "security pass" later does not find
what was designed out from the start.

---

## 8. Frontend tests

| Concern | Requirement |
|---|---|
| Component states | Loading, empty, error, populated and disabled states are all asserted |
| Form validation | Client validation rejects what the contract rejects |
| Server errors | Every error code the component can receive has defined, visible behaviour |
| Accessibility | Interactive elements are labelled and keyboard reachable |
| End-to-end | The primary journey is covered once, in a real browser |
| Responsive check | Verified by looking at the page at desktop and mobile widths |

**Rule:** a component test does not replace opening the page. A blank screen passes many component tests.

---

## 9. What not to test

| Do not test | Why |
|---|---|
| Framework internals | Not the code's responsibility |
| Trivial getters and setters | No behaviour to assert |
| Private implementation details | The test breaks on every refactor and proves nothing |
| Third-party library behaviour | Not this project's contract |
| Exact log strings | Brittle; assert structured fields instead |
| Call counts on mocks | Tests the implementation, not the outcome |

A test that must change every time the implementation is refactored is testing the wrong thing.

---

## 10. Coverage

Coverage percentage is a weak signal and not a target.

What is required instead, regardless of percentage:

- Every tenant-scoped resource has an isolation test.
- Every permission check has a denial test.
- Every provider error class is mapped and tested.
- Every endpoint has validation and failure-path tests.
- Every deletion path proves derived data is removed.
- Every agent budget terminates a run correctly.
- Every tool risk class is gated correctly.

---

## 11. Provider and external-service testing

| Rule | Detail |
|---|---|
| Default suite | Uses the fake provider; never the network |
| Fake fidelity | The fake implements the full interface, including error modes and streaming |
| Live tests | Quarantined, manually triggered, budget-capped, never part of the default run |
| Recorded fixtures | Realistic payloads captured once and versioned, not invented |
| Integration providers | Tested against realistic fixtures; live calls are quarantined |

---

## 12. Regression discipline

1. **A failing test is never deleted** to make a suite pass.
2. **A skipped or expected-failure test requires a recorded reason** and a follow-up.
3. **A bug fix starts with a failing test.**
4. **Behaviour changes update the test and the documentation together.**
5. **A flaky test is fixed or removed with a reason** — never retried until green.

---

## 13. Running tests

- The suite runs with a single documented command per application.
- The suite is fast enough to run before every change.
- Long-running suites are not normal. If it is slow, something is sleeping that should be waiting.
- Tests run in parallel safely because they share no state.

---

## 14. What this document does not cover

- Test architecture and layering rationale → [`../architecture/testing-architecture.md`](../architecture/testing-architecture.md)
- CI pipeline contents → [`../architecture/deployment-architecture.md`](../architecture/deployment-architecture.md)
- Gateway-specific test cases → [`../architecture/ai-gateway.md`](../architecture/ai-gateway.md), §12
- Tool and agent test cases → [`../architecture/agents-and-tools.md`](../architecture/agents-and-tools.md), §12
- Security posture → [`../security/security-guidelines.md`](../security/security-guidelines.md)
