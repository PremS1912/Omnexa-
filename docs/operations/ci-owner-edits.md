# CI workflow: fixed locally, owner must land it

Muse's GitHub app cannot create/modify `.github/workflows/` files
(no `workflows` permission). The fixes below are **already made in
the local `.github/workflows/ci.yml`** on the fix branch; the owner
only needs to push/merge that file through a route that can touch
workflows (normal git push from their machine, or the GitHub web
editor). Until it lands on `main`, CI on GitHub still runs the old
file — do not treat a green run there as proof of these gates.

## What changed in ci.yml
1. **Secret-scan (H19):** removed the invalid `args:` input from
   `gitleaks-action@v2`, added `GITHUB_TOKEN` env. Checkout already
   had `fetch-depth: 0`. `.gitleaks.toml` allowlist regexes are now
   anchored (`^...$`).
2. **Echo deploy jobs removed (H20):** `deploy-staging` /
   `deploy-production` printed success and deployed nothing; they
   are deleted, along with the `target_env` dispatch input.
   Deployment is Render Blueprint sync/manual
   (`deploy-render.md`). If a real deploy is wired later (e.g.
   Render deploy hook secret + post-deploy `/healthz`), add it as a
   new job that actually calls it — never echo-only.
3. **Contract check pathspec:** `../../packages/contracts/openapi.yaml`
   (was a no-op from `apps/api`).
4. **Locked backend install:** `uv sync --frozen` from
   `apps/api/uv.lock` (uv pinned 0.14.0); all tools via
   `uv run --no-sync`. No more unpinned `pip install ruff mypy ...`.
5. **Coverage gate in CI:** `pytest -q --cov --cov-report=term`
   (threshold `fail_under=75` in `apps/api/pyproject.toml`).
6. **Node 22** in frontend + contract-drift (was EOL 20); single
   root `package-lock.json` for contract-drift.
7. **Browser e2e job:** Playwright chromium auth journey against a
   real API + Postgres, with health waits that fail loudly. Check
   for `1 passed`, not `1 skipped`.
8. **Permissions/concurrency/timeouts:** top-level
   `permissions: contents: read` (dropped `packages: write`),
   concurrency cancels superseded PR runs (not main), every job
   `timeout-minutes: 30`.
9. **Integration job:** needs `secret-scan` too; health-wait loop
   replaces `sleep 5` and dumps compose logs on failure.
10. **Dependabot** (`.github/dependabot.yml`): weekly
    actions/npm/pip/docker updates. Note: pip ecosystem does not
    update `uv.lock`; regenerate with `uv lock` when it proposes
    `pyproject.toml` changes.

## After landing on main, verify
- secret-scan job runs gitleaks and passes;
- backend contract step can fail (touch `openapi.yaml` in a
  throwaway PR);
- browser-e2e reports passed (not skipped);
- no job prints deploy success.
