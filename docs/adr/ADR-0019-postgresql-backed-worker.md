# ADR-0019 — PostgreSQL-Backed Integration Worker

**Status:** Accepted — P16

---

## Context

Integration actions and webhook processing must continue after an API request ends. The worker must survive API restarts, avoid duplicate execution, recover abandoned work, and remain deployable without adding a message broker or cache.

PostgreSQL already stores jobs, leases, idempotency records, approvals, audit records, and integration state. Reusing it keeps the deployment topology small and gives the worker the same transactional and tenant-isolation boundary as the API.

## Decision

Run one or more `apps/worker` processes that poll `jobs` with `FOR UPDATE SKIP LOCKED`, claim a row with a random token and lease, execute the job outside the API request path, and update the row only while holding the original claim token.

The worker supports the P16 job types:

- `integration.action`
- `integration.webhook`

The worker renews leases while a job is active, observes cancellation requests, retries transient failures with bounded backoff, and relies on stale-lease recovery when a process dies. No Redis, Kafka, RabbitMQ, or equivalent broker is introduced.

## Consequences

**Positive:**

- Jobs survive API and worker restarts.
- Multiple workers can share the same PostgreSQL database without a broker.
- Claim tokens prevent stale workers from completing or failing a job claimed by another worker.
- Cancellation, retries, lease recovery, and idempotency use the same database as the API.
- The deployment adds one process, not a new infrastructure service.

**Negative:**

- Polling adds database read traffic proportional to worker count and poll interval.
- PostgreSQL becomes a scheduling dependency and must be monitored for connection-pool and lock pressure.
- A worker crash after an external side effect but before job completion still requires provider idempotency keys or an explicit reconciliation strategy.

## Alternatives Considered

- **Redis or another broker.** Rejected for P16 because it adds a new service, secret, backup path, and failure mode before measured queue volume exists.
- **In-process API background tasks.** Rejected because API restarts would lose work and long-running provider calls would compete with request handling.
- **Database advisory locks only.** Rejected because lease recovery, cancellation, retry state, and idempotency still require durable job rows.

## Operational Requirements

- Migrations run before API or worker startup and are never run automatically by either process.
- `DATABASE_URL`, worker lease/poll settings, and integration encryption configuration are supplied by the environment.
- Worker logs contain job IDs and error codes but never credentials, raw webhook bodies, or provider payloads.
- Worker scaling is horizontal; each replica uses a distinct `WORKER_ID` and the database claim lock prevents double execution.
- Lease expiry is the failure detector. A dead worker's job becomes available after `WORKER_LEASE_SECONDS`.

## Related

- ADR-0015: forward-only database migrations
- ADR-0016: new infrastructure requires an ADR
- `docs/architecture/integrations.md`: integration execution and webhook semantics
- `docs/architecture/deployment-architecture.md`: runtime topology and migration gating
