# Directory Conventions

**Status:** M0 — governance. These conventions bind every new file added from M2 onward. The target tree
is defined in [`../architecture/repository-layout.md`](../architecture/repository-layout.md).

---

## 1. The principle

**A new file's location follows from its responsibility.** If the correct location is unclear, the
responsibility is unclear — which is the actual problem to solve first.

No file is placed in a directory because "it was convenient". A misplaced file becomes a file that is
imported from the wrong layer, and layer violations are how a modular monolith decays.

---

## 2. Top-level directories

| Directory | Holds | Does not hold |
|---|---|---|
| `apps/` | Deployable artefacts, one per directory | Libraries consumed by other apps |
| `packages/` | Shared, consumed code: generated contracts, config presets | Anything that runs as a process |
| `infra/` | Container, compose and database bootstrap configuration | Application logic |
| `docs/` | Governance, architecture, development, security, ADRs | Code, fixtures or generated output |
| `scripts/` | Development and operational scripts | Application logic imported at runtime |
| `ai/` | Local AI artifacts — model weights, datasets, checkpoints, virtual environments | Anything tracked by Git |
| `.github/` | CI workflows, templates | Anything else |

**Rule:** adding a **new top-level directory** is an architectural statement. It is recorded with a
reason, not decided in passing.

---

## 3. Backend layout

```
apps/api/
├─ pyproject.toml
├─ alembic.ini
├─ migrations/               Alembic environment and revisions
├─ tests/                    unit · integration · api
└─ src/omnexa/
   ├─ main.py
   ├─ core/                  config · logging · errors · security · ids · clock
   ├─ db/                    engine · session · base · unit of work
   ├─ api/v1/                versioned HTTP surface (routes are thin)
   ├─ domains/               bounded contexts — see §4
   ├─ jobs/                  background and scheduled work
   └─ observability/         correlation, metrics, provider/tool/job records
```

| Location | Belongs there |
|---|---|
| `core/` | Cross-cutting concerns used by everything: settings, logging, error taxonomy, identifiers, clock, security primitives |
| `db/` | Engine construction, session management, base model, unit of work |
| `api/v1/routes/` | Request parsing, dependency wiring, response shaping — nothing else |
| `domains/<domain>/` | Everything the domain owns |
| `jobs/` | Job definitions and scheduling, each delegating to a domain service |
| `observability/` | Instrumentation helpers used by domains, never business logic |

**Rules:**

- **`core/` contains no domain logic.** If it knows what a conversation is, it is in the wrong place.
- **`routes/` contains no business logic and does not query the database.** It calls a service.
- **A route file mirrors the resource**, not the HTTP verb: `conversations.py`, not `get_conversations.py`.
- **`main.py` wires, it does not implement.** Application factory, lifespan and router registration.

---

## 4. Domain module shape

Every domain uses the same internal shape. This is what makes the codebase navigable, and it is how a
domain can later be extracted without archaeology.

```
domains/<domain>/
├─ __init__.py        re-exports the public service interface only
├─ models.py          SQLAlchemy models — owned here, imported by nobody else
├─ schemas.py         Pydantic request/response and internal schemas
├─ repository.py      data access: queries, filters, tenant scoping
├─ service.py         business logic
├─ deps.py            API-layer dependency wiring
└─ exceptions.py      domain error types
```

| File | Belongs there | Never |
|---|---|---|
| `models.py` | Table definitions for tables this domain owns | Business logic, queries, schemas |
| `schemas.py` | Validation and transfer types | Database models, ORM queries |
| `repository.py` | Query construction and persistence | Business rules, provider calls, HTTP types |
| `service.py` | Rules and orchestration | HTTP framework imports, ORM session handling, another domain's models |
| `deps.py` | Wiring a service for a route | Business logic |
| `exceptions.py` | Domain error types | HTTP status codes |

**Rules:**

- **Every domain has the same shape**, even when a file is initially small. Consistency removes the
  question of where something goes.
- **Do not create files speculatively.** Create a file when there is real content for it — but never
  place that content elsewhere because the file does not yet exist.
- **A file approaching ~150 lines is a warning sign**, not a target.

---

## 5. Frontend layout

```
apps/web/src/
├─ app/            routes (App Router)
├─ features/       feature-scoped UI, hooks and API calls
├─ components/     reusable presentation components
├─ lib/            API client, query client, auth, formatting
├─ hooks/          cross-feature hooks
└─ styles/         design tokens and global styles
```

| Location | Belongs there |
|---|---|
| `app/` | Routing, layouts and page composition only |
| `features/<feature>/` | Components, hooks and API calls that belong to one feature |
| `components/` | Components used by more than one feature |
| `lib/` | Infrastructure: the generated client wrapper, query configuration, formatting |
| `hooks/` | Hooks that genuinely span features |
| `styles/` | Tokens and global styles |

**Rules:**

- **Feature-first, not type-first.** A component used by one feature lives in that feature.
- **Promote, do not pre-emptively share.** A component moves to `components/` when a second feature
  needs it, not in anticipation.
- **Page files compose; they do not implement.** A large amount of logic inside `app/` is a signal that
  the logic belongs in `features/`.
- **No API URL is written by hand.** All calls go through the generated contract client in `lib/`.

---

## 6. Tests

| Rule | Detail |
|---|---|
| Tests live inside the app they test | `apps/api/tests`, `apps/web/tests` |
| Structure mirrors the source | A module's tests are found where the module is |
| One test file per source module | Not one file per test category |
| Shared fixtures are explicit modules | Never imported implicitly or created inline repeatedly |

**Rule:** test directories are never shared between apps. A shared test fixture is a shared dependency,
and shared dependencies between apps are what prevent apps from being extracted.

---

## 7. Files that must not exist

| Never created | Why |
|---|---|
| `utils.py`, `helpers.ts`, `common.ts` | No defined responsibility; attracts everything |
| A file with two responsibilities | Edited for one reason, breaks for another |
| `__init__.py` containing logic | Package initialisers import; they do not implement |
| A route file per HTTP verb | Routes are per resource |
| A circular import | The boundary is wrong; fix the boundary |
| A shared "types" file spanning domains | Each domain owns its own types |

---

## 8. Adding a file — the checklist

Before creating a file, answer these:

1. **What is its single responsibility?** If the answer has an "and", it is two files.
2. **Which layer does it belong to?** API, domain, repository, infrastructure or frontend.
3. **Which domain owns it?** Cross-cutting concerns go to `core/` and are rare.
4. **Does a file for this responsibility already exist?** Prefer extending the right file over adding a
   near-duplicate.
5. **Will this file stay under the size threshold?** If not, plan the split now.
6. **Does its name state its responsibility?** See
   [naming-conventions.md](naming-conventions.md).
7. **Can it be imported from where it needs to be used without violating a boundary?**

If questions 2, 3 or 7 cannot be answered cleanly, the design is not ready — that is the finding.

---

## 9. The short version

1. **Location follows responsibility**, never convenience.
2. **Every domain has the same shape.**
3. **`routes/` composes, `service.py` decides, `repository.py` persists.**
4. **Feature-first on the frontend; promote rather than pre-share.**
5. **No `utils` module. No file with two responsibilities.**
6. **A new top-level directory is an architectural decision.**

---

## 10. What this document does not cover

- Full target tree and milestone attribution → [`../architecture/repository-layout.md`](../architecture/repository-layout.md)
- Identifier naming → [naming-conventions.md](naming-conventions.md)
- Broader code structure rules → [coding-standards.md](coding-standards.md)
- Where generated contracts live → [`../architecture/api-strategy.md`](../architecture/api-strategy.md), §12
