# Deployment Runbook

**Status:** P33 Canonical Operational Standard

> **Reality check (2026-12-19):** there is no staging environment, no
> GHCR image promotion, and no automated backup schedule today. The
> only real deployment is the Render Blueprint
> ([deploy-render.md](deploy-render.md)) and/or single-host Compose
> (`infra/compose/docker-compose.prod.yml`). Sections below describing
> staging/GHCR/promotion are the target process, not current fact —
> do not cite them as evidence a step happened.


---

## 1. Scope & Core Principles

This runbook defines the operational procedure for deploying Omnexa across Staging and Production environments.

### Guiding Principles:
- **Single Immutable Artifact:** The container images (`omnexa-api`, `omnexa-web`, `omnexa-worker`) built during the CI quality gate are promoted directly between environments. Images are never rebuilt for production.
- **Migrations:** Compose-prod runs one dedicated `api-migrate` job (`RUN_MIGRATIONS=false` on api/worker). Render free tier has no pre-deploy job, so the single API instance migrates in its entrypoint — an accepted deviation, unsafe with >1 instance.
- **Private Database & Services:** PostgreSQL is deployed within private internal container networks or VPC subnets with zero public ingress.
- **Environment Isolation:** Secrets and environment-specific parameters are injected strictly via deployment environment secrets, never committed or baked into Docker layers.
- **Manual Production Approval:** Production deployments require explicit owner sign-off and trigger.

---

## 2. Environment Architecture & URLs

| Environment | Purpose | Target Hosts / Network | Ingress Access |
|---|---|---|---|
| **Staging** | Production-shaped synthetic verification | Private internal bridge / VPC | Owner only (VPN/Auth Proxy) |
| **Production** | Live tenant workloads | Private internal bridge / VPC | TLS Reverse Proxy (443) -> Web & API |

---

## 3. Pre-Deployment Checklist

Before triggering a release to Staging or Production:
1. [ ] CI quality gates on `main` are green (mypy, ruff, pytest, vitest, contract drift, schema drift, gitleaks).
2. [ ] Immutable image tags (`${GITHUB_SHA}`) have been verified and built.
3. [ ] If database changes are included, review Alembic migration files to verify they are non-destructive and backward-compatible (ADR-0015).
4. [ ] Production pre-deployment database backup has completed and its checksum verified (`scripts/ops/backup.sh`).

---

## 4. Step-by-Step Staging Deployment

Staging deployments occur automatically upon merge to `main` via CI/CD, or manually via operator run:

### Step 4.1: Execute Gated Migrations
```bash
docker run --rm \
  --network omnexa-staging-net \
  -e DATABASE_URL="${STAGING_DATABASE_URL}" \
  ghcr.io/omnexa/omnexa-api:${TARGET_IMAGE_SHA} \
  alembic upgrade head
```
*If this step fails, abort immediately. Do not proceed to service restart.*

### Step 4.2: Update Application Services
Deploy new container revisions using the immutable image SHA:
```bash
# Example for Docker Compose on host:
export IMAGE_TAG="${TARGET_IMAGE_SHA}"
docker compose -f infra/compose/docker-compose.staging.yml up -d --no-build
```

### Step 4.3: Execute Verification Suite
```bash
./scripts/ops/verify_deployment.sh "${STAGING_API_URL}" "${STAGING_WEB_URL}"
```

---

## 5. Step-by-Step Production Deployment

Production deployment is a deliberate, approved action.

### Step 5.1: Create Pre-Deployment Backup
```bash
export DATABASE_URL="${PROD_DATABASE_URL}"
./scripts/ops/backup.sh /var/backups/omnexa/pre_deploy
```

### Step 5.2: Execute Gated Migrations
```bash
docker run --rm \
  --network omnexa-prod-net \
  -e DATABASE_URL="${PROD_DATABASE_URL}" \
  ghcr.io/omnexa/omnexa-api:${PROMOTED_IMAGE_SHA} \
  alembic upgrade head
```

### Step 5.3: Promote Immutable Application Containers
```bash
export IMAGE_TAG="${PROMOTED_IMAGE_SHA}"
docker compose -f infra/compose/docker-compose.prod.yml up -d --no-build
```

### Step 5.4: Post-Deployment Smoke & Health Verification
```bash
./scripts/ops/verify_deployment.sh "${PROD_API_URL}" "${PROD_WEB_URL}"
```
Verify:
1. `GET /healthz` returns `{"status": "healthy"}`.
2. `GET /readyz` returns `{"status": "ready", "checks": [{"name": "database", "status": "pass"}]}`.
3. Web root loads cleanly with status `200`.

---

## 6. Failure & Escalation

If any verification step fails in Production:
1. Immediately consult the [Rollback Runbook](rollback-runbook.md).
2. Do not attempt unapproved manual database edits.
