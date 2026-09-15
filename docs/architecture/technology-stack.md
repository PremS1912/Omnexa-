# Technology Stack

**Status:** M0 — decisions are fixed. Tools are installed and confirmed in M2 (Docker Compose stack);
application dependencies are installed in the phases that own them.

The stack is chosen to be **boring, mainstream, provider-independent and container-first**. Every
choice below is either mandated by the owner or made because it minimises long-term risk. New
technology requires justification and, where it is infrastructure, an ADR
(ADR-0016).

---

## 1. Recorded development environment

Observed on the owner's machine at M0. Recorded because several stack decisions follow directly from
these constraints.

| Component | Observed | Consequence |
|---|---|---|
| Operating system | Windows 11 | Development host only; deployment target is Linux |
| CPU / RAM | 16 logical cores / 47.9 GB | Comfortable for a modular monolith; no constraint |
| GPU | NVIDIA GeForce RTX 2060, **6 GB VRAM** | Cannot host meaningful local models — see [local-ai-and-hardware.md](local-ai-and-hardware.md) |
| GPU driver / CUDA | Driver 610.74, CUDA UMD 13.3 | Sufficient for driver-level use; not a training platform |
| Python (host) | 3.14.7, plus a 3.15.0 release candidate | **Too new to be the application runtime** — ADR-0002 |
| Python (venv) | `ai/venvs/base`, 3.14.7, no packages installed | Local artifact only; never tracked |
| Node.js / npm | v24.19.0 / 11.17.0 | Modern; suitable for the frontend toolchain |
| Docker CLI | Installed | Usable only once the daemon is running (M1 task) |
| Docker daemon | Not reachable at M0 | Must be started before M2; data root must move off the system drive |
| WSL2 | Version 2, `docker-desktop` distribution only | No Linux development distribution yet — M1/M2 decision |
| Git / Git LFS | Installed | Ignore and LFS hardening is an M1 task |
| PostgreSQL client | Not installed | Expected — PostgreSQL runs in a container |
| Free disk space | System drive has limited headroom | Container images and AI artifacts must not land on the system drive |

---

## 2. Backend stack

| Concern | Choice | Rationale |
|---|---|---|
| Language | **Python** | Mandated. Strongest ecosystem for AI, crawling, data and integrations. |
| Runtime | **Python 3.12** in Linux containers | Best third-party wheel coverage at the time of writing. The host 3.14 install is for tooling only (ADR-0002). |
| Web framework | **FastAPI** | Async-first, Pydantic-native, generates the OpenAPI contract that the frontend consumes. |
| ASGI server | **Uvicorn** in development, **Gunicorn with Uvicorn workers** in production | Standard, well-understood process model. |
| Validation & settings | **Pydantic v2** and `pydantic-settings` | One typed configuration object, validated at startup; no scattered `os.environ` reads. |
| ORM | **SQLAlchemy 2.x**, async via **asyncpg** | Explicit queries, typed models, mature migration story. |
| Migrations | **Alembic** | The only serious companion to SQLAlchemy; forward-only policy (ADR-0015). |
| Database | **PostgreSQL** | Mandated. Relational integrity plus `pgvector` for embeddings in one engine (ADR-0009). |
| Vectors | **pgvector** extension | Avoids introducing a second datastore before there is evidence to justify one. |
| HTTP client | **httpx** | Async, used by both application code and the test client. |
| Password hashing | **argon2-cffi** (argon2id) | Current best practice for password storage. |
| Tokens | **PyJWT** | Access tokens plus rotating refresh tokens; no opaque session store needed initially. |
| Structured logging | **structlog** | JSON logs with bound correlation IDs. |
| Lint & format | **Ruff** | One fast tool for both, replacing several. |
| Type checking | **mypy** in strict mode on new code | Types are treated as a correctness tool, not documentation. |
| Testing | **pytest**, `pytest-asyncio`, **httpx**, **testcontainers** | Real PostgreSQL in tests; SQLite is never used (ADR-0005). |

---

## 3. Frontend stack

| Concern | Choice | Rationale |
|---|---|---|
| Framework | **Next.js** (App Router) with **React** | Routing, server rendering and streaming responses fit the conversational product. |
| Language | **TypeScript** in strict mode | No implicit `any`, no untyped API boundaries. |
| Styling | **Tailwind CSS** with headless primitives | Consistent design tokens without a heavyweight component library. |
| Server state | **TanStack Query** | Caching, retries, invalidation and streaming integration handled uniformly. |
| Runtime validation | **Zod** | Validates data at the boundary where TypeScript cannot. |
| API types | **openapi-typescript** output committed to `packages/contracts` | The frontend cannot drift from the backend contract (ADR-0017). |
| Markdown & code | A markdown renderer with syntax highlighting and sanitisation | Model output is never rendered as raw HTML. |
| Unit & component tests | **Vitest** with Testing Library | Fast, aligned with Vite-based tooling. |
| End-to-end tests | **Playwright** | Real browser verification of the full stack. |

---

## 4. Infrastructure and tooling

| Concern | Choice | Rationale |
|---|---|---|
| Local orchestration | **Docker Compose** | One command brings up API, web and PostgreSQL. |
| Container images | Multi-stage builds, non-root users, pinned base versions | Small images, smaller attack surface. |
| CI | **GitHub Actions** | Repository already lives on GitHub. |
| Background work (early) | **Database-backed job records with a worker process** | No broker to operate until a measured need exists. |
| Background work (later) | Redis and a task queue — **only with an ADR** | Introduced when scheduling, throughput or delivery guarantees demand it. |
| Secrets (development) | `.env` file, ignored by Git, with `.env.example` documenting keys | Never committed; never logged. |
| Secrets (production) | Platform secret store or container secrets | No secret in an image or a repository. |
| Git large files | **Git LFS** for model and binary artefacts | Keeps the repository usable. |
| Editor consistency | `.editorconfig` | Removes whitespace and line-ending churn. |

---

## 5. Deliberately rejected for now

Each of these is a **future option, not a current prohibition** — but each requires evidence and an
ADR before it is adopted.

| Rejected | Why not now | Revisit when |
|---|---|---|
| Microservices | Split boundaries before they exist creates distributed complexity with none of the benefit | A single domain shows a measured scaling or isolation problem (Phase 30) |
| Kubernetes | Operates a cluster the project does not need | Multi-service deployment with real availability requirements |
| Message broker (Kafka and similar) | No event-driven requirement exists | Genuine event streaming with multiple independent consumers |
| Redis | No cache or queue pressure yet | Measured cache hit value or job throughput limits |
| Celery, Dramatiq, RQ, Temporal | Adds an operational dependency before scheduling exists | Workflows outgrow database-backed jobs (Phase 24) |
| Dedicated vector database | A second datastore to operate and back up | Retrieval quality or scale outside PostgreSQL's reach (ADR-0009) |
| Search engine (Elasticsearch and similar) | PostgreSQL search is sufficient at this scale | Full-text requirements exceed what PostgreSQL serves |
| GraphQL | Adds a second contract and a resolver layer to maintain | Not planned (ADR-0006) |
| ORM-free raw SQL everywhere | Loses type safety and migration alignment | Never as a default; raw SQL is permitted for measured hot paths |
| NoSQL document store | The domain is relational | Not planned |
| Electron / desktop shell | The product is a web platform | Not planned |
| Mobile applications | Premature surface area | Product demand (out of current roadmap) |
| Model training frameworks at build time | Heavy dependencies on a 6 GB GPU machine | Phase 27, interfaces and documentation only |
| Proprietary or source-available components that restrict self-hosting | Conflicts with the self-hosting requirement | Never for core platform components |

---

## 6. Dependency policy

1. **Every dependency is justified** in the change that introduces it, with the alternative
   considered.
2. **Every dependency is pinned.** Application dependencies are locked; base images are pinned by
   tag or digest. Floating ranges are not acceptable for application dependencies.
3. **Runtime dependencies are kept minimal.** A dependency that saves ten lines but adds a
   transitive tree of forty packages is rejected.
4. **Abandoned dependencies are not adopted.** Maintenance activity and licence are checked before
   adoption.
5. **Licence compatibility is verified** before a dependency becomes load-bearing. Copyleft
   licences in the core platform require an explicit owner decision.
6. **Vulnerabilities are scanned in CI** from M1 onward; a known-exploitable advisory blocks the
   build.
7. **A dependency is never imported without first confirming it is declared** in the owning app's
   dependency manifest.
8. **Vendor SDKs are confined to the AI Gateway adapters** and are never imported by domain code
   (ADR-0008).

---

## 7. Version policy

- **Application runtime versions are pinned exactly**, including the Python minor version inside the
  container. Two developers on different Python minors is a class of bug this project will not have.
- **Node is pinned** through a version file and CI, not "whatever is installed".
- **PostgreSQL runs a single major version across development, test and production.** A different
  major version in tests invalidates the tests.
- **Upgrades are deliberate changes.** A runtime or database upgrade is its own change with its own
  testing, never a side effect of another task.

---

## 8. What this document does not cover

- Where each technology lives in the tree → [repository-layout.md](repository-layout.md)
- Provider interfaces and capability contracts → [ai-gateway.md](ai-gateway.md)
- Schema, query and migration conventions → [database-strategy.md](database-strategy.md)
- Test layering and tooling usage → [testing-architecture.md](testing-architecture.md)
- Local model and hardware strategy → [local-ai-and-hardware.md](local-ai-and-hardware.md)
