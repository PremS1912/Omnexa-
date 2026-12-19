# Staging Verification Checklist

**Status:** P33 Canonical Operational Standard

> **Reality check (2026-12-19):** there is no staging environment, no
> GHCR image promotion, and no automated backup schedule today. The
> only real deployment is the Render Blueprint
> ([deploy-render.md](deploy-render.md)) and/or single-host Compose
> (`infra/compose/docker-compose.prod.yml`). Sections below describing
> staging/GHCR/promotion are the target process, not current fact —
> do not cite them as evidence a step happened.


This checklist must be executed on the Staging environment prior to requesting production release sign-off.

---

## 1. Pre-Deployment Checks
- [ ] Staging database connection is healthy.
- [ ] Current staging schema version matches previous release.
- [ ] Target container image SHA matches the CI build artifact.

## 2. Migration Execution
- [ ] `alembic upgrade head` completes with returncode `0`.
- [ ] No table locking timeouts or lock wait spikes observed.
- [ ] `alembic current` confirms head revision.

## 3. Post-Deployment Service Health
- [ ] `GET /healthz` returns `HTTP 200` with `status: healthy`.
- [ ] `GET /readyz` returns `HTTP 200` with `status: ready` and database check `pass`.
- [ ] Web application root (`/`) returns `HTTP 200`.
- [ ] Worker container is running and polling without error logs.

## 4. Synthetic Journey Verification
- [ ] **Authentication Journey:** Able to sign in, obtain JWT tokens, and refresh tokens.
- [ ] **Chat / Gateway Journey:** Able to create conversation and stream completion.
- [ ] **Agent / Action Journey:** Able to schedule job and observe worker execution.
- [ ] **Admin / Health Dashboard:** Able to access platform status.

## 5. Security & Isolation Verification
- [ ] Tenant boundaries intact (queries strictly scoped by `organization_id`).
- [ ] No plaintext secrets emitted to application stdout logs.
- [ ] Staging database has zero public internet exposure.

---

**Staging Sign-Off:**
- **Evaluated Image SHA:** `__________________________`
- **Evaluated Alembic Revision:** `__________________________`
- **Sign-off Date:** `__________________________`
- **Owner Sign-off:** `[  ] APPROVED FOR PRODUCTION`
