# Rollback Runbook

**Status:** P33 Canonical Operational Standard

> **Reality check (2026-12-19):** there is no staging environment, no
> GHCR image promotion, and no automated backup schedule today. The
> only real deployment is the Render Blueprint
> ([deploy-render.md](deploy-render.md)) and/or single-host Compose
> (`infra/compose/docker-compose.prod.yml`). Sections below describing
> staging/GHCR/promotion are the target process, not current fact —
> do not cite them as evidence a step happened.


---

## 1. Rollback Strategy & Limitations

Per ADR-0015, **database migrations in Omnexa are forward-only and immutable**. Downgrade scripts are not tested in CI and must never be relied upon for production rollbacks.

### Rollback Taxonomy:

1. **Scenario A: Application-Only Rollback (Backward-Compatible Schema)**
   - The new deployment introduced a backend bug, regression, or UI error.
   - The database schema changes (if any) are backward-compatible with the previous application release.
   - **Remedy:** Fast container image rollback to the previous immutable image SHA.

2. **Scenario B: Breaking Schema / Migration Failure Rollback**
   - A schema migration was executed that broke backward-compatibility or failed mid-execution.
   - **Remedy:** Restore the database from the pre-deployment backup (`scripts/ops/restore.sh`) and redeploy the previous image SHA, or craft an emergency forward corrective migration.

---

## 2. Scenario A Procedure: Application-Only Rollback

*Estimated Recovery Time: < 2 minutes*

1. Retrieve the previous known-good immutable image SHA from the release record (e.g. `PREVIOUS_IMAGE_SHA=a1b2c3d`).
2. Update the container runtime to use `PREVIOUS_IMAGE_SHA`:
   ```bash
   export IMAGE_TAG="${PREVIOUS_IMAGE_SHA}"
   docker compose -f infra/compose/docker-compose.prod.yml up -d --no-build
   ```
3. Run deployment verification:
   ```bash
   ./scripts/ops/verify_deployment.sh "${PROD_API_URL}" "${PROD_WEB_URL}"
   ```
4. Verify application error logs in stdout:
   ```bash
   docker logs --tail=100 omnexa-api
   docker logs --tail=100 omnexa-worker
   ```

---

## 3. Scenario B Procedure: Disaster Database Recovery & Rollback

*Estimated Recovery Time: 5–15 minutes (depending on DB size)*

1. **Stop Mutation Traffic:**
   Temporarily put API into maintenance mode or stop worker containers:
   ```bash
   docker stop omnexa-worker omnexa-api
   ```
2. **Verify Pre-Deployment Backup:**
   Locate the pre-deployment backup archive created in Step 5.1 of the deployment runbook:
   ```bash
   BACKUP_FILE="/var/backups/omnexa/pre_deploy/omnexa_backup_PREDEPLOY.dump"
   sha256sum -c "${BACKUP_FILE}.sha256"
   ```
3. **Restore Database:**
   ```bash
   export TARGET_DATABASE_URL="${PROD_DATABASE_URL}"
   ./scripts/ops/restore.sh "${BACKUP_FILE}"
   ```
4. **Deploy Previous Application Version:**
   ```bash
   export IMAGE_TAG="${PREVIOUS_IMAGE_SHA}"
   docker compose -f infra/compose/docker-compose.prod.yml up -d --no-build
   ```
5. **Verify Recovery:**
   ```bash
   ./scripts/ops/verify_deployment.sh "${PROD_API_URL}" "${PROD_WEB_URL}"
   ```
6. **Root Cause Analysis & Corrective Migration:**
   Any fix to the faulty migration must be authored as a new, forward-only migration. Never modify committed migration files (ADR-0015).
