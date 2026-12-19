# CI workflow edits only the owner can make

**Why this document exists:** Muse's GitHub app access cannot create or
modify files under `.github/workflows/` (GitHub blocks workflow edits from
apps without the `workflows` permission). The three fixes below are exact,
copy-paste edits for the repository owner to make in
`.github/workflows/ci.yml` on GitHub (web editor is fine). Until they are
made, the statements in the README/roadmap about CI remain as described
here — do not treat a green-looking pipeline as proof these ran.

---

## 1. Secret-scan job is broken (gitleaks)

Current step:

```yaml
      - name: Secret scan with Gitleaks
        uses: gitleaks/gitleaks-action@v2
        with:
          args: detect --source . --report-format json --report-path gitleaks-report.json
```

Problems: `gitleaks-action@v2` has no `args` input (the value is ignored
with a warning), and the action requires `GITHUB_TOKEN` in its environment
to scan commits — without it the job fails. Note `deploy-staging`
`needs: [integration, secret-scan]`, so this also blocks that job.

Replace the step with exactly:

```yaml
      - name: Secret scan with Gitleaks
        uses: gitleaks/gitleaks-action@v2
        env:
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}
```

(The checkout step above it already sets `fetch-depth: 0`, which the
action needs. `.gitleaks.toml` in the repo root is picked up
automatically.)

## 2. Staging/production deploy jobs only `echo`

The `deploy-staging` and `deploy-production` jobs contain 14 `echo`
statements and deploy nothing, while printing lines like "Production
deployment verified." A green run of these jobs is **not** a deployment.

Owner choice — either delete both jobs, or disable them until a real
deploy exists by adding one line to each job:

```yaml
  deploy-staging:
    if: false # placeholder echo job; see docs/operations/ci-owner-edits.md
```

```yaml
  deploy-production:
    if: false # placeholder echo job; see docs/operations/ci-owner-edits.md
```

When a real deploy is wired (e.g. a Render deploy hook stored as a
repository secret, called with `curl -fsS -X POST "$RENDER_DEPLOY_HOOK"`),
replace the echo steps with the real command plus a post-deploy
`/healthz` check against the public URL, and remove the `if: false`.

## 3. OpenAPI contract check is a no-op (wrong pathspec)

In the `backend` job (working directory `./apps/api`):

```yaml
      - name: Verify OpenAPI contract is current
        run: git diff --exit-code -- packages/contracts/openapi.yaml
```

Run from `apps/api`, that pathspec matches nothing, so the check always
passes even if the committed contract is stale. Replace with exactly:

```yaml
      - name: Verify OpenAPI contract is current
        run: git diff --exit-code -- ../../packages/contracts/openapi.yaml
```

---

## 4. Coverage gate + API e2e in the backend job

Added 2026-12-19 (branch `muse/100-e2e`): coverage configuration in
`apps/api/pyproject.toml` (`[tool.coverage.run]` /
`[tool.coverage.report]`, `fail_under = 75`; measured 76.27% —
14,949/19,600 statements over 422 tests) and an API-level e2e suite
marked `e2e` under `apps/api/tests/e2e/`. The e2e tests already run
inside `pytest -q` (they live under `tests/`), but CI does not install
`pytest-cov`, so the coverage gate cannot run there yet. Two edits in
the `backend` job:

Install step — add `pytest-cov` (pinned to the lockfile version):

```yaml
          pip install ruff mypy pytest pytest-asyncio pytest-cov==4.1.0 httpx pytest-testcontainers alembic
```

Test step — replace `run: pytest -q` with the gated run (the gate
threshold itself lives in `pyproject.toml`, not here):

```yaml
      - name: Run tests with coverage gate
        run: pytest -q --cov --cov-report=term
```

Optionally, for a separately visible e2e signal, add after it:

```yaml
      - name: Run API e2e journey
        run: pytest -q -m e2e
```

Note the CI PostgreSQL image is already `pgvector/pgvector:pg16`, so
migration `0025` creates the optional `embedding_vector` column in CI
and the e2e pgvector test exercises the real SQL path there. No
workflow change is needed for that.

## 5. Node 22 in CI + Playwright browser e2e job

The web Dockerfile already uses `node:22-alpine` (LTS); the `frontend`
and `contract-drift` jobs still set up Node 20 (EOL April 2026).
Change both occurrences of:

```yaml
          node-version: "20"
```

to:

```yaml
          node-version: "22"
```

A Playwright spec (`apps/web/tests/e2e/auth.spec.ts`:
register → dashboard → login → dashboard) exists but no CI job runs
it. It needs the API and a browser. Add a job like:

```yaml
  browser-e2e:
    runs-on: ubuntu-latest
    steps:
      - name: Checkout repository
        uses: actions/checkout@v4
      - name: Set up Node.js
        uses: actions/setup-node@v4
        with:
          node-version: "22"
          cache: 'npm'
          cache-dependency-path: package-lock.json
      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: Start PostgreSQL
        run: |
          docker run -d --name postgres-test \
            -e POSTGRES_DB=omnexa -e POSTGRES_USER=omnexa \
            -e POSTGRES_PASSWORD=<redacted> \
            -p 5432:5432 pgvector/pgvector:pg16
          for i in {1..30}; do
            docker exec postgres-test pg_isready -U omnexa && break
            sleep 1
          done
      - name: Install and start API
        working-directory: ./apps/api
        env:
AUTH_ACCESS_TOKEN_SECRET: <redacted>
          INTEGRATION_ENCRYPTION_KEY: "01234567890123456789012345678901"
DATABASE_URL: <redacted>
          APP_ENV: test
          AI_PROVIDER: test
        run: |
          pip install uv
          uv sync --frozen --no-dev
          uv run alembic upgrade head
          nohup uv run uvicorn omnexa.main:app --host 127.0.0.1 --port 8000 &
          for i in {1..30}; do
            curl -fsS http://127.0.0.1:8000/healthz && break
            sleep 1
          done
      - name: Install web dependencies and browser
        run: |
          npm ci
          npx playwright install --only-shell chromium
      - name: Run browser e2e
        working-directory: ./apps/web
        run: npx playwright test tests/e2e/auth.spec.ts --project=chromium --reporter=list
```

(The spec skips with a stated reason if the API is unreachable, so a
green run of this job should be checked for `1 passed`, not
`1 skipped`.)

---

## After editing

Push to a branch / open a PR and confirm: the `secret-scan` job runs
gitleaks and passes, the backend job's contract step can actually fail
(test by touching `packages/contracts/openapi.yaml` in a throwaway PR),
and no job prints deploy success without deploying.
