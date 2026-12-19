# Production Verification Checklist

**Status:** P33 Canonical Operational Standard

> **Reality check (2026-12-19):** there is no staging environment, no
> GHCR image promotion, and no automated backup schedule today. The
> only real deployment is the Render Blueprint
> ([deploy-render.md](deploy-render.md)) and/or single-host Compose
> (`infra/compose/docker-compose.prod.yml`). Sections below describing
> staging/GHCR/promotion are the target process, not current fact —
> do not cite them as evidence a step happened.


This checklist must be executed by the operator immediately after promoting an approved release to Production.

---

## 1. Release Authorization & Pre-Flight
- [ ] Staging verification checklist completed and signed off.
- [ ] Explicit owner approval recorded.
- [ ] Pre-deployment database backup executed and verified (`scripts/ops/backup.sh`).
- [ ] Previous production image SHA documented in rollback plan.

## 2. Gated Migration Verification
- [ ] Ephemeral migration container completed `alembic upgrade head` cleanly (exit code 0).
- [ ] Live schema drift validation clean (`scripts/validate_schema_drift.py`).

## 3. Production Service Promotion
- [ ] Promoted API container running with target immutable image SHA.
- [ ] Promoted Web container running with target immutable image SHA.
- [ ] Promoted Worker container running with target immutable image SHA.
- [ ] Zero build step occurred during promotion (`--no-build`).

## 4. Post-Promotion Verification
- [ ] Automated verification script passed (`./scripts/ops/verify_deployment.sh`).
- [ ] Liveness endpoint healthy (`GET https://api.omnexa.dev/healthz`).
- [ ] Readiness endpoint ready (`GET https://api.omnexa.dev/readyz`).
- [ ] Web frontend returns HTTP 200 (`GET https://omnexa.dev`).
- [ ] OpenAPI schema contract verified (`GET https://api.omnexa.dev/openapi.json`).
- [ ] Production database connection pool healthy.
- [ ] Structured JSON logging active with zero critical errors.

## 5. Rollback Preparedness Check
- [ ] In the event of regression, previous image SHA is immediately dispatchable per [Rollback Runbook](rollback-runbook.md).

---

**Release Finalization:**
- **Release Version:** `v1.0.0`
- **Promoted Image SHA:** `__________________________`
- **Previous Image SHA (Rollback):** `__________________________`
- **Deployment Timestamp (UTC):** `__________________________`
- **Status:** `[  ] LIVE AND VERIFIED`
