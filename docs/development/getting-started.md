# Getting Started

**Status:** the application exists and runs (see the honest phase status in
the [README](../../README.md#project-status) and the
[roadmap](../architecture/roadmap-and-definition-of-done.md)). This page is
the shortest path to a running local stack and the verification commands.

---

## 1. What exists today

```
Omnexa-/
├─ apps/api/        FastAPI backend (Python 3.12, SQLAlchemy, Alembic)
├─ apps/web/        Next.js frontend (installable PWA)
├─ apps/worker/     PostgreSQL-backed job worker entrypoint
├─ packages/        contracts (generated OpenAPI + TypeScript types), config
├─ infra/           Dockerfiles and Docker Compose stacks
├─ docs/            architecture, development, operations, security, ADRs
└─ ai/              local AI artifacts — never tracked by Git
```

## 2. Prerequisites

- **Python 3.12** (canonical backend runtime, ADR-0002) and
  [uv](https://docs.astral.sh/uv/) for the locked dependency install
- **Node.js 22 + npm** for the frontend (matches CI and the web Docker image)
- **PostgreSQL** — via Docker Compose (below) or any local instance
- **Docker** (optional, for the full Compose stack)

No large AI models are downloaded without explicit owner approval.

## 3. Run it with Docker Compose (full stack)

```bash
docker compose -f infra/compose/docker-compose.yml up -d
docker compose -f infra/compose/docker-compose.yml --profile migrate run --rm api-migrate
```

API on `http://localhost:8000` (`/healthz`, `/docs` outside production),
web on `http://localhost:3000`.

## 4. Run it without Docker (API + web separately)

Configuration is documented key-by-key in
[`.env.example`](../../.env.example) and
[environment-variables.md](environment-variables.md). Minimum for the API:
`DATABASE_URL` and `AUTH_ACCESS_TOKEN_SECRET`.

```bash
# Backend
cd apps/api
uv sync --frozen            # locked install from uv.lock
export DATABASE_URL=postgresql+psycopg://omnexa:changeme@localhost:5432/omnexa
export AUTH_ACCESS_TOKEN_SECRET=dev-only-not-real
uv run alembic upgrade head
PYTHONPATH=src uv run uvicorn omnexa.main:app --reload --port 8000

# Frontend (separate terminal) — install ONCE at the repo root
# (npm workspaces, single root package-lock.json), then run the web app
npm ci
cd apps/web
npm run dev                 # http://localhost:3000
```

### AI provider configuration (one config for everything)

Gateway chat/streaming, content generation, model routing and the agent
loop all read the same keys: `AI_PROVIDER`, `AI_BASE_URL`, `AI_API_KEY`,
`AI_MODEL`.

- **Default is OmniRoute** (`AI_PROVIDER=omniroute`, ADR-0024): with
  no OmniRoute running/configured, AI endpoints fail closed with 503
  even locally. Run it (`--profile omniroute` in Compose, or
  docs/operations/omniroute.md) and set `OMNIROUTE_API_KEY`, or:
- **Development/test:** set `AI_PROVIDER=test` (or empty) — a
  deterministic test adapter answers locally. It is labelled as such
  and rejected in production.
- **Production:** set a real provider or AI endpoints fail closed with
  503. `ollama` needs `AI_BASE_URL`; `openai_compatible`, `vllm` and
  `cloud` (a real OpenAI-compatible HTTP endpoint) also need
  `AI_API_KEY`. Agent-loop runs additionally need `AI_MODEL`.
- Web search is separate and fail-closed: set `SEARCH_PROVIDER=brave`
  and `SEARCH_API_KEY` for real results (see
  [web-search.md](../architecture/web-search.md)).

## 5. Verify (CI-equivalent commands)

```bash
# Backend (needs a test PostgreSQL: TEST_DATABASE_URL or DATABASE_URL)
cd apps/api
uv run ruff check . && uv run ruff format --check .
uv run mypy --strict .
uv run alembic upgrade head
uv run pytest -q

# Contracts (OpenAPI YAML + generated TypeScript must stay in sync)
uv run python scripts/generate_openapi.py --output ../../packages/contracts/openapi.yaml
cd ../../packages/contracts && npm run generate && npm run check

# Frontend
cd ../../apps/web
npm run lint:check && npm run format && npm run typecheck
npm run contract:check
npm run test
npm run build
```

## 6. Deploy

One-click Render Blueprint (free tier, installable PWA):
[deploy-render.md](../operations/deploy-render.md). Read its caveats first —
free tier has no worker, ephemeral disks, and an expiring database.

## 7. Repository hygiene rules

| Rule | Reason |
|---|---|
| **Nothing under `ai/` is ever committed** | Model weights, datasets, checkpoints, venvs |
| **No `.env` file is ever committed** | Only `.env.example` documents configuration keys |
| **No secret enters the repository** | Including temporarily, including in a test |
| **No large binary without LFS rules** | A committed model file is effectively permanent |
| **No generated artifact is committed** beyond generated API contracts | Build output and caches are disposable |

## 8. Where to read next

- Architecture: [system-overview.md](../architecture/system-overview.md)
- Roadmap and honest phase status:
  [roadmap-and-definition-of-done.md](../architecture/roadmap-and-definition-of-done.md)
- Decisions: [ADR log](../adr/README.md)
- Change process: [workflow.md](workflow.md) and
  [CONTRIBUTING.md](../../CONTRIBUTING.md)
- Known CI/workflow owner edits:
  [ci-owner-edits.md](../operations/ci-owner-edits.md)
