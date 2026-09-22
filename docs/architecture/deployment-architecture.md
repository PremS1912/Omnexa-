# Deployment Architecture

**Status:** P33 — Staging and Production deployment architecture complete with immutable image promotion, gated forward-only database migrations, backup/restore procedures, proven rollback, and operational runbooks.

---

## 1. Environments

Three environments, one shape. Configuration differs; the artifact does not.

| Environment | Purpose | Data | Access |
|---|---|---|---|
| **Development** | Local work on Windows / WSL2 | Synthetic | The owner's machine only |
| **Staging** | Production-shaped verification before release | Synthetic, production-like volume | Owner only |
| **Production** | Real users | Real, protected | Owner only |

**Rules:**

1. **The same container image is promoted**, never rebuilt per environment (ADR-0020).
2. **Production data never enters development or staging.**
3. **Staging mirrors production's shape** — same services, same configuration mechanism, same
   migration path — so a staging pass is evidence.
4. **No environment is configured by editing files inside a container.**
5. **Alembic migrations run as a separate, gated step prior to application rollout** and are never run automatically on API process startup (ADR-0015).
6. **Application rollback relies on previous immutable container image SHA / digest**; backward-incompatible schema recovery relies on backup restore and forward corrective migration (ADR-0015).

---

## 2. Local development

One command brings up the full stack.

```
infra/compose/docker-compose.yml
   ├─ api          FastAPI application, hot reload, bind-mounted source
   ├─ worker       PostgreSQL-backed integration job runner
   ├─ web          Next.js frontend, hot reload
   └─ postgres     PostgreSQL, single major version shared with every environment
```

**Rules:**

1. **Container data lives off the system drive.** Docker's data root is relocated before the first
   image pull — the system drive does not have the headroom.
2. **`ai/` is excluded from every build context.** It holds large artifacts and virtual environments.
3. **The Compose stack starts from a clean checkout** with no manual steps beyond configuration.
4. **Development and test use the same PostgreSQL major version** as production (ADR-0005).
5. **Migrations are an explicit command**, never automatic on container start.

---

## 3. Configuration

| Rule | Detail |
|---|---|
| Single source | One typed settings object, validated at startup |
| Fail fast | A missing or invalid required setting stops the process at boot, not at first use |
| No defaults for secrets | A secret has no default value, ever |
| Environment separation | Environment name is explicit; behaviour that differs by environment is declared in one place |
| Documented keys | `.env.example` lists every key with a description and a safe placeholder |
| No secrets in images | Secrets arrive as environment or mounted secrets, never baked into a layer |
| No configuration in code | Environment-specific values never appear as literals in application code |

A process that starts with invalid configuration and fails later, at the first request, has already
failed — it just has not said so yet.

---

## 4. Build and artifacts

- **Multi-stage builds**, with the runtime stage containing only what execution needs.
- **Non-root users** in every image.
- **Base images pinned** by tag or digest, updated deliberately.
- **Dependencies installed from a lock file**, never resolved fresh at build time.
- **Deterministic builds**: the same commit produces the same image contents.
- **Build context excludes** `ai/`, virtual environments, test output, local databases and `.env`
  files.

---

## 5. Migrations in the deployment path

```
1. build and publish the image
2. run migrations as a separate, gated step       ← never automatic on app boot
3. verify the schema state
4. deploy the application
5. verify health and readiness
```

**Rules:**

1. **Migrations run before the new application version starts**, as their own step with their own
   failure handling.
2. **Migrations are forward-only** (ADR-0015). Recovery is restore plus a corrective migration, not a
   downgrade.
3. **A failed migration halts the deployment.** Continuing with a mismatched schema is worse than a
   failed deploy.
4. **Destructive migrations use the two-step pattern** with explicit approval.
5. **Migrations are tested from zero in CI** on every change.

---

## 6. Health and readiness

| Endpoint | Purpose | Checks |
|---|---|---|
| `/healthz` | Liveness | Process is running. **No dependency checks** |
| `/readyz` | Readiness | Database reachable, required configuration loaded, critical dependencies available |

**Rules:** liveness never depends on an external service, or a downstream outage restarts a perfectly
healthy process; readiness returning unhealthy removes the instance from rotation rather than
restarting it; and neither endpoint leaks configuration or version details beyond what is safe.

---

## 7. Runtime topology

Current target is a single host running containerised services behind a TLS-terminating reverse proxy.
This is sufficient and is not replaced until a measured requirement demands it.

```
              TLS reverse proxy
                     │
         ┌────────────┴────────────┐
         ▼                         ▼
      web (Next.js)             api (FastAPI)
                                    │
                                    ▼
                               PostgreSQL
                      (relational · pgvector · jobs)
                                    ▲
                                    │
                              worker (polling)

   Out of process, isolated:  sandbox · browser runtime
```

**Rules:**

1. **Database port is not exposed publicly.**
2. **Services communicate over an internal network**, not the public internet.
3. **Isolated runtimes have no inbound access** and tightly controlled egress.
4. **Scaling is horizontal only for stateless services.** No session state lives in an API process.
5. **New infrastructure requires an ADR** (ADR-0016).

---

## 8. Backups, restore and disaster recovery

| Rule | Detail |
|---|---|
| Automated backups | Scheduled, with a documented frequency and retention |
| **Verified restore** | A restore is performed and confirmed on a schedule. An unverified backup is not a backup |
| Off-host storage | Backups do not live only on the host they protect |
| Encryption | Backups are encrypted at rest |
| Recovery objectives | Recovery time and recovery point objectives are documented |
| Documented procedure | A written, step-by-step restore runbook exists and has been followed |
| Credentials | A backup does not contain recoverable credentials beyond what the retention policy requires |

---

## 9. Release process

```
1. milestone complete, all gates passed
2. deploy to staging
3. run the verification checklist on staging
4. review changes, migrations and risks
5. obtain explicit approval
6. run migrations in production
7. deploy the application
8. verify health, readiness and the primary user journey
9. confirm the release
```

**Rules:**

1. **No automatic production deployment.** Release is a deliberate, approved action.
2. **Every release has a rollback position**: the previous image digest is known and restorable.
3. **Every release states what changed** — including migrations, configuration and dependencies.
4. **A release is verified after deployment**, not assumed to have worked because it started.

---

## 10. Operations

| Concern | Approach |
|---|---|
| Logging | Structured JSON to stdout, collected centrally where available |
| Correlation | Every log line carries a request or job identifier |
| Metrics | Application and infrastructure metrics collected from Phase 28 onward |
| Alerts | Alert on user-visible symptoms, not on every internal fluctuation |
| Runbooks | Documented for restore, migration failure, certificate renewal, credential rotation |
| Access | Operational access is the owner's, with credentials held in a secret store |
| Time synchronisation | System clocks are correct, because token validation and audit depend on it |

---

## 11. Portability

OMNEXA is developed on Windows and deployed on Linux. That is only safe if portability is verified,
not assumed.

- **No Windows-specific paths, shell invocations or line-ending assumptions** in application code.
- **Path handling uses the standard library**, never string concatenation.
- **Line endings are normalised** through a repository-level configuration.
- **Case sensitivity is assumed** — Linux is case-sensitive even though Windows is not, so imports and
  file references use exact casing.
- **The container is the deployment truth**, not the development machine.

---

## 12. What this document does not cover

- Concrete environment variables → [../development/environment-variables.md](../development/environment-variables.md)
- Secrets handling in depth → [security-architecture.md](security-architecture.md), §5
- Migration authoring rules → [database-strategy.md](database-strategy.md), §5
- CI pipeline contents → [testing-architecture.md](testing-architecture.md), §12
- Local setup steps → [../development/getting-started.md](../development/getting-started.md)
