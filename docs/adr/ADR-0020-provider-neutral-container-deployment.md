# ADR-0020 — Provider-Neutral Container Release Pipeline and Immutable Image Promotion

**Status:** Accepted — P33

---

## Context

Phase P33 requires deploying Omnexa to Staging and Production environments following the deployment architecture:
1. The exact same container artifact/image built and validated in CI must be promoted between environments without rebuilding.
2. A database migration step using Alembic must run separately as a gate prior to application rollout and must never execute automatically on API process startup.
3. Database backups, restore procedures, and rollback runbooks must be defined, verified, and follow ADR-0015 (forward-only migrations; application rollback via previous immutable image digest, disaster schema recovery via restore-and-forward migration).
4. Zero unapproved infrastructure: per ADR-0016, no Kubernetes, Redis, Kafka, or complex orchestrators may be introduced without justification.
5. All secrets must be injected from the deployment environment/secret store, never baked into container layers or committed.
6. The deployment target must remain provider-neutral (supporting standard OCI/Docker container hosts such as Linux VM Docker Compose, AWS ECS, GCP Cloud Run, or Azure Container Apps) while establishing the canonical operational contracts and automation.

## Decision

1. **Immutable Versioned OCI Artifacts:**
   CI builds and tags container images using immutable commit SHAs (`${{ github.sha }}`) and semantic version tags (`${{ github.ref_name }}`). The mutable tag `latest` is never used for rollback or production verification.

2. **Gated Multi-Environment Pipeline:**
   - **CI & Quality Gates:** Linting, static typing, contract drift, unit/integration tests, migration-from-zero verification, gitleaks secret scanning, and container artifact builds.
   - **Staging Deployment:** Automatic on push to `main` following successful quality gates. Executes migration check -> Alembic upgrade -> Staging service rollout -> Staging health & primary journey validation.
   - **Production Deployment:** Requires manual workflow dispatch or GitHub Environment approval gate. Uses the exact immutable image SHA tested in Staging. Never rebuilds container layers.

3. **Separated Migration Step:**
   Database migrations (`alembic upgrade head`) execute in an ephemeral runner container connected directly to the target environment's database before the API/worker/web service containers are swapped or updated. If migrations fail, application rollout is immediately halted.

4. **Rollback Architecture:**
   - **Application Rollback:** Revert service container images to the previous known-good immutable commit SHA/digest.
   - **Database Recovery:** Because ADR-0015 enforces forward-only migrations and forbids destructive downgrades, backward-incompatible schema rollbacks are resolved by restoring from a pre-deployment database backup or applying a forward corrective migration.

5. **Operational Runbooks & Automation:**
   Canonical operational scripts and documentation are maintained under `scripts/ops/` and `docs/operations/`, providing tested procedures for backup, restore validation, health checks, and smoke journeys.

## Consequences

**Positive:**
- Enforces 100% parity between staging verification and production execution.
- Eliminates "works in staging but fails in prod" caused by environment rebuild discrepancies.
- Zero extra infrastructure costs or complexity (strictly adheres to ADR-0016).
- Clear, auditable operator runbooks for backup, disaster recovery, and rollback.

**Negative:**
- Forward-only migrations require careful two-phase rollouts for breaking database changes (expand in release N, contract in release N+1).

## Related

- `docs/architecture/deployment-architecture.md`
- `docs/adr/ADR-0005-postgresql-everywhere.md`
- `docs/adr/ADR-0015-forward-only-migrations.md`
- `docs/adr/ADR-0016-no-new-infrastructure-without-adr.md`
- `docs/adr/ADR-0019-postgresql-backed-worker.md`
