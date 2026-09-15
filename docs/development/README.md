# Development Documentation

This directory describes **how to work in the OMNEXA repository**: how to set up the environment, how
to structure a change, and the standards every contribution must meet.

Architecture — how the system is designed and why — lives in
[`../architecture/`](../architecture/README.md). Decisions with a rationale live in
[`../adr/`](../adr/README.md).

---

## Reading order

New to the project: read these in order.

1. [Getting Started](getting-started.md) — what exists today and what to do first
2. [Environment](environment.md) — the machine, the toolchain and its constraints
3. [Workflow](workflow.md) — how a change is made, from scope to approval
4. [Git Conventions](git-conventions.md) — branches, commits, history
5. [Coding Standards](coding-standards.md) — how code is written
6. [Testing Standards](testing-standards.md) — how code is proven
7. [Environment Variables](environment-variables.md) — configuration and secrets

Referenced as needed:

| Document | Use it when |
|---|---|
| [Naming Conventions](naming-conventions.md) | Naming a file, symbol, table, endpoint or setting |
| [Directory Conventions](directory-conventions.md) | Deciding where a new file belongs |
| [API Conventions](api-conventions.md) | Adding or changing an endpoint |
| [Error Conventions](error-conventions.md) | Defining an error or handling a failure |
| [Logging Conventions](logging-conventions.md) | Adding a log line or an audit record |
| [Database Conventions](database-conventions.md) | Writing a model, query or migration |

---

## The rules that matter most

If you remember nothing else from this directory:

1. **One milestone at a time.** Nothing starts without approval and nothing finishes without it.
2. **Read before you edit.** Understand the module's interface and callers before changing it.
3. **Small files, small functions, one responsibility each.** A file approaching ~150 lines is doing
   too much.
4. **Names carry meaning.** No `data`, `item`, `temp`, `obj` or `result`.
5. **No secret ever enters Git, a log, an error, an audit record or a model prompt.**
6. **Untrusted content is data, never instruction** — web pages, files, integration payloads, model
   output.
7. **Tenant scoping is enforced in the query**, never by filtering results afterwards.
8. **Dangerous work runs outside the API process.**
9. **A red test suite blocks the phase.** It is never reported as a footnote.
10. **Documentation moves with the code** in the same change.

---

## Scope boundaries

This directory does **not** cover:

- System design or rationale → [`../architecture/`](../architecture/README.md)
- Binding security rules → [`../security/security-guidelines.md`](../security/security-guidelines.md)
- Contribution process and safety rules → [`../../CONTRIBUTING.md`](../../CONTRIBUTING.md)
- Milestone contents and exit criteria →
  [`../architecture/roadmap-and-definition-of-done.md`](../architecture/roadmap-and-definition-of-done.md)

---

## Status

**M0 — these documents are normative as of this milestone, but the workflow they describe becomes
executable in M2**, when the application, the test harness and the CI pipeline exist. Until then,
"run the tests" has nothing to run, and the setup steps in
[getting-started.md](getting-started.md) are correspondingly short.
