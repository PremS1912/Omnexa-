# Release Runbook

**Status:** P33 Canonical Operational Standard

> **Reality check (2026-12-19):** there is no staging environment, no
> GHCR image promotion, and no automated backup schedule today. The
> only real deployment is the Render Blueprint
> ([deploy-render.md](deploy-render.md)) and/or single-host Compose
> (`infra/compose/docker-compose.prod.yml`). Sections below describing
> staging/GHCR/promotion are the target process, not current fact —
> do not cite them as evidence a step happened.


---

## 1. Release Lifecycle & Strategy

Omnexa releases follow Semantic Versioning (`vMAJOR.MINOR.PATCH`) governed by the M0–M10 Milestone architecture.

### Stages of a Release:
```
1. Milestone Validation & Quality Gates (CI)
                     │
                     ▼
2. Immutable Artifact Build & SHA Pinning
                     │
                     ▼
3. Staging Deployment & Automated Verification
                     │
                     ▼
4. Owner Release Review & Approval Gate
                     │
                     ▼
5. Production Pre-Deployment Backup
                     │
                     ▼
6. Gated Production Migration (`alembic upgrade head`)
                     │
                     ▼
7. Production Container Promotion
                     │
                     ▼
8. Post-Deployment Verification Checklist
```

---

## 2. Release Roles & Approvals

- **Release Owner:** Single project owner and operator.
- **Approval Requirement:** Explicit manual sign-off required prior to production database migration and image promotion.

---

## 3. Preparing a Release Candidate

1. **Verify Git Working Tree:**
   ```bash
   git status
   git diff --check
   ```
2. **Review CI Matrix Results:**
   Ensure all 11 CI pipeline stages (backend lint/type/tests, frontend lint/type/vitest, contracts, migrations from zero, secret scanning, container build) have passed on `main`.
3. **Record Immutable Commit SHA:**
   Note the target commit SHA (e.g. `bb8cf27`). This SHA will identify all container artifacts throughout promotion.

---

## 4. Staging Promotion & Sign-Off

1. Promote image `:${COMMIT_SHA}` to Staging environment.
2. Complete the [Staging Verification Checklist](staging-verification-checklist.md).
3. Review audit logs for unexpected error codes or query performance anomalies.

---

## 5. Production Execution & Tagging

1. Follow the [Deployment Runbook](deployment-runbook.md) for production migration and promotion.
2. Execute the [Production Verification Checklist](production-verification-checklist.md).
3. Once verified healthy, apply the git release tag:
   ```bash
   git tag -a v1.0.0 -m "Release v1.0.0 - Omnexa Platform M10 Final Convergence"
   git push origin v1.0.0
   ```
4. Record the previous image SHA in the release log as the designated rollback target.
