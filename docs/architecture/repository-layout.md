# Repository Layout

**Status:** M0 — target layout. Only `docs/`, `ai/`, `README.md`, `CONTRIBUTING.md` and `.gitignore`
exist today. Every other path below is created by the milestone noted against it.

---

## 1. Why this layout

OMNEXA will eventually contain a backend, a frontend, a background worker, an isolated code-execution
sandbox and generated API contracts. The layout is chosen so those pieces can be added **by
occupying a directory**, not by reorganising the repository.

The layout is a **monorepo with explicit app/package separation**:

- `apps/` holds deployable artefacts. Each is independently buildable and independently runnable.
- `packages/` holds things consumed by apps rather than deployed — generated contracts, shared
  configuration presets.
- `infra/` holds everything needed to run the system locally and in production.
- `docs/` holds governance and design.
- `ai/` holds local AI artifacts and is **never tracked by Git**.

---

## 2. Target tree

```
Omnexa-/
├─ .github/
│  ├─ workflows/                     CI pipelines                          (M1)
│  └─ PULL_REQUEST_TEMPLATE.md       change checklist                       (M1)
├─ .gitattributes                    binary/LFS rules                       (M1)
├─ .gitignore                        ignore rules                           [exists — hardened in M1]
├─ .dockerignore                     image build context exclusions         (M1)
├─ .editorconfig                     editor consistency                     (M1)
├─ .env.example                      documented configuration keys          (M1)
├─ README.md                         project entry point                    [exists]
├─ CONTRIBUTING.md                   contribution & development rules       [exists]
├─ LICENSE                           owner decision — deferred
│
├─ apps/
│  ├─ api/                           FastAPI backend — the modular monolith  (M2)
│  │  ├─ pyproject.toml              dependencies, tooling config
│  │  ├─ alembic.ini                 migration configuration
│  │  ├─ migrations/                 Alembic environment and revisions
│  │  ├─ tests/                      unit · integration · api
│  │  └─ src/omnexa/
│  │     ├─ main.py                  app factory, lifespan, router wiring
│  │     ├─ core/                    config · logging · errors · security · ids · clock
│  │     ├─ db/                      engine · session · base · unit of work
│  │     ├─ api/v1/                  versioned HTTP surface
│  │     │  ├─ router.py
│  │     │  └─ routes/               thin controllers only
│  │     ├─ domains/                 bounded contexts — see §4
│  │     ├─ jobs/                    background and scheduled work
│  │     └─ observability/           correlation IDs, metrics, provider/tool/job records
│  │
│  ├─ web/                           Next.js frontend                        (M2)
│  │  ├─ package.json
│  │  ├─ tests/                      unit · component · e2e
│  │  └─ src/
│  │     ├─ app/                     routes (App Router)
│  │     ├─ features/                feature-scoped UI + hooks + api calls
│  │     ├─ components/              reusable presentation components
│  │     ├─ lib/                     api client, query client, auth, formatting
│  │     ├─ hooks/                   cross-feature hooks
│  │     └─ styles/                  design tokens and global styles
│  │
│  ├─ worker/                        background job runner                   (M6/M9)
│  └─ sandbox/                       isolated code-execution image           (M6)
│
├─ packages/
│  ├─ contracts/                     TypeScript types generated from OpenAPI  (M2)
│  └─ config/                        shared tsconfig / lint / format presets  (M2)
│
├─ infra/
│  ├─ compose/                       docker-compose for dev, test, prod       (M2)
│  ├─ docker/                        Dockerfiles for api, web, sandbox        (M2)
│  └─ postgres/init/                 extensions and bootstrap SQL             (M2)
│
├─ docs/
│  ├─ architecture/                  how and why the system is built          [M0]
│  ├─ development/                   how to work in this repository          [M0]
│  ├─ security/                      security guidelines                      [M0]
│  ├─ operations/                    deployment, backup, runbooks            (M10)
│  └─ adr/                           Architecture Decision Records           [M0]
│
├─ scripts/                          development and operations scripts      (M1)
│
└─ ai/                               local AI artifacts — NEVER tracked       [exists]
   ├─ backups/  checkpoints/  datasets/  logs/
   ├─ models/   projects/     reports/   tools/
   └─ venvs/     base/               local Python virtual environment
```

**`ai/` is deliberately excluded from Git** and from every build context. It holds model weights,
datasets, checkpoints, experiment output and local virtual environments — all of which are large,
machine-specific and never shareable through the repository.

---

## 3. Rules for the layout

1. **One deployable per directory under `apps/`.** Nothing in `apps/` imports from another app
   except through `packages/contracts` or the HTTP API.
2. **`packages/` is consumed, not deployed.** If it runs as a process, it belongs in `apps/`.
3. **`infra/` contains no application logic.** Configuration and orchestration only.
4. **`docs/` is versioned with the code** and moves in the same change as the behaviour it describes.
5. **Nothing outside `ai/` stores model weights, datasets or large binaries.**
6. **Test directories live inside the app they test** (`apps/api/tests`, `apps/web/tests`) so a
   single app can be tested, built and extracted independently.
7. **No new top-level directory** is added without recording the reason — a new top-level entry is an
   architectural statement.

---

## 4. Domain module shape

Every bounded context under `apps/api/src/omnexa/domains/` uses the same internal shape. Consistency
here is what makes the codebase navigable and keeps the monolith from decaying into a big ball of mud.

```
domains/<domain>/
├─ __init__.py        re-exports the domain's public service interface only
├─ models.py          SQLAlchemy models — owned by this domain, imported by nobody else
├─ schemas.py         Pydantic request/response and internal data-transfer schemas
├─ repository.py      data access only — queries, filters, tenant scoping
├─ service.py         business logic only — no HTTP types, no vendor SDKs
├─ deps.py            dependency wiring for the API layer
└─ exceptions.py      domain-specific error types
```

**Enforced rules:**

| Rule | Reason |
|---|---|
| `service.py` never imports FastAPI or any HTTP type | Business logic must be callable from jobs, agents and tests without a request context |
| `repository.py` never imports the AI Gateway | Data access must not trigger paid, slow or non-deterministic calls |
| `models.py` is imported only inside its own domain | Tables are private to the domain that owns them |
| No query returns ORM objects across the domain boundary | Domain-to-domain traffic uses schemas, so schema changes stay local |
| `exceptions.py` defines domain errors, never HTTP status codes | HTTP mapping is the API layer's responsibility |
| Every public service method takes an explicit acting user/organisation context | Tenant scoping is never implicit or optional |

---

## 5. Naming conventions for paths

| Kind | Convention | Example |
|---|---|---|
| Directories | `kebab-case`, plural for collections | `ai-gateway/`, `conversations/` |
| Python packages | `snake_case`, singular domain name | `integrations/`, `conversations/` |
| React route segments | `kebab-case` | `app/opportunities/`, `app/api-keys/` |
| Test files (Python) | `test_<subject>.py` | `test_conversation_service.py` |
| Test files (TypeScript) | `<Subject>.test.tsx` | `MessageList.test.tsx` |
| Migrations | `NNNN_<verb>_<subject>` | `0012_add_message_usage_columns` |
| ADRs | `ADR-NNNN-<slug>.md` | `ADR-0003-uuidv7-primary-keys.md` |

---

## 6. What this document does not cover

- Tooling versions and framework choices → [technology-stack.md](technology-stack.md)
- Detailed naming rules for code symbols → [../development/naming-conventions.md](../development/naming-conventions.md)
- Directory rules in day-to-day practice → [../development/directory-conventions.md](../development/directory-conventions.md)
- Which milestone builds which directory → [roadmap-and-definition-of-done.md](roadmap-and-definition-of-done.md)
