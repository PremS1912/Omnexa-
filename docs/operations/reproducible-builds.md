# Reproducible builds

How dependency versions are pinned, and what still floats.

## Python (API / worker)

- The real lockfile is `apps/api/uv.lock`. The `uv.lock` at the repo
  root is an empty stub (no packages) and is not used by anything.
- `infra/docker/api/Dockerfile` copies `apps/api/pyproject.toml` +
  `apps/api/uv.lock` and runs `uv sync --frozen --no-dev` with a
  pinned `uv==0.14.0`. `--frozen` fails the build if the lockfile and
  `pyproject.toml` drift apart, instead of silently resolving newer
  versions. The runner stage copies that virtualenv.
- Local equivalent: `cd apps/api && uv sync --frozen` (includes the
  dev tools: ruff, mypy, pytest).

## JavaScript (web)

- `package-lock.json` at the repo root is the lockfile;
  `infra/docker/web/Dockerfile` and CI install with `npm ci`, which
  installs exactly the locked tree.
- The web image moved from `node:20.12-alpine` (Node 20 EOL) to
  `node:22-alpine` (LTS). CI still sets up Node 20 — owner edit in
  `docs/operations/ci-owner-edits.md` §5.

## Dependency upgrades — 2026-12-19 decision record

The previously deferred majors were attempted on branch
`muse/100-e2e` in this VM (npm install from the public registry
worked) and kept only where the full frontend verification passed.
Exact locked versions after the upgrade:

| Package | Before | After (locked) | Verdict |
|---|---|---|---|
| next | 14.2.35 | 15.5.31 | Upgraded (`^15.5.0`) |
| react / react-dom | 18.3.1 | 19.3.1 | Upgraded (`^19.1.0`) |
| @types/react(-dom) | 18.x | 19.x | Upgraded with React |
| @types/node | 20.x | 22.x | Upgraded (Node 22 LTS) |
| @testing-library/react | 14.x | 16.3.3 | Upgraded (React 19 support) |
| @tanstack/react-query | 5.103.1 | 5.103.1 | Range floor raised to `^5.62.0` (React 19 peer); locked version unchanged |
| vitest | 1.6.1 | 3.2.7 | Upgraded (`^3.2.0`) |
| eslint | 8.57.1 (EOL) | 9.39.5 | Upgraded (`^9.39.0`), flat config |
| @typescript-eslint/* | 7.18.0 | 8.76.0 | Upgraded (`^8.0.0`, ESLint 9 peer) |
| eslint-config-prettier | 9.1.2 | 10.x | Upgraded (`^10.0.0`) |
| eslint-plugin-react-hooks | 4.6.2 | 5.x | Upgraded (`^5.0.0`) |
| httpx (Python) | 0.26.0 | 0.29.0 | Upgraded, pinned `==0.29.0`, re-locked |

Verification after the upgrade (this VM, Node 24 host; Docker/CI use
Node 22): `npm ci`-equivalent install clean with a single React
19.3.1 in the tree, frontend unit tests **45/45**, `tsc --noEmit`
clean, ESLint 9 lint clean, Prettier clean, `next build` passes
(8 static pages, standalone output), Playwright auth e2e passes
against the real API. Backend: httpx 0.29.0 verified on the e2e +
search + RAG + delegation suites and the full backend run.

Notes and deliberate non-upgrades:

- ESLint 9 uses flat config: `apps/web/.eslintrc.js` became
  `apps/web/eslint.config.js`, wrapping the unchanged rule set with
  `@eslint/eslintrc` FlatCompat. `lint:check` is now
  `eslint "**/*.{ts,tsx}"` (the `--ext` flag is gone in flat config),
  and the `lint` script no longer calls deprecated `next lint`.
  Generated `next-env.d.ts` (Next 15 adds a routes type reference)
  is lint-ignored.
- Not attempted: Next 16 / React 19.3 is current, but Next 16
  (16.5.3 at the time), ESLint 10 (10.17.0) and Vitest 5 (5.1.2)
  are further majors that should land one at a time with the same
  full verification, not stacked onto this change. ESLint 9.39.5
  already prints an upstream "no longer supported" deprecation
  warning because ESLint 10 exists; plan the ESLint 10 step next.
- `packages/config` carries the same ESLint 9 ranges as `apps/web`
  so the workspace resolves one ESLint; it has no flat config of its
  own (its `lint` script is not wired into CI).

## CI tools — owner action required

`.github/workflows/ci.yml` currently installs unpinned tools
(`pip install ruff mypy pytest ...`, `pip install uv`,
`uv pip install --system .`), so CI can change behaviour when a new
tool version ships, and it does not use `apps/api/uv.lock`.

Muse cannot push workflow-file changes, so this must be edited on
GitHub by the owner. Replace the install step with the locked sync,
run from `apps/api`:

```yaml
- name: Install locked dependencies
  working-directory: apps/api
  run: |
    pip install "uv==0.14.0"
    uv sync --frozen
```

and run the checks through the synced environment
(`uv run ruff ...`, `uv run mypy ...`, `uv run pytest ...`), or pin
the individual tools to the versions in `apps/api/uv.lock`
(ruff 0.16.8, mypy 1.8.0, pytest 8.0.0, pytest-asyncio 0.23.3,
httpx 0.29.0, alembic 1.20.0 at the time of writing).
`pytest-testcontainers` is installed by CI but is not in the
lockfile at all; either pin it in CI or add it to the dev
dependencies and re-lock.

## Still floating

- Base images `python:3.12-slim` and `node:22-alpine` float by patch
  version. Pinning by digest is possible but needs a refresh cadence
  for security updates; not done here.
- Docker builds were not run when this note was written (no Docker
  daemon in the build environment); the `uv sync --frozen --no-dev`
  step was verified outside Docker from a clean copy of
  `pyproject.toml` + `uv.lock`.
