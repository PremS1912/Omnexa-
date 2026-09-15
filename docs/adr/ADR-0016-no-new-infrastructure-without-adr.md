# ADR-0016 — New Infrastructure Requires an ADR Before Adoption

**Status:** Accepted — M0

---

## Context

OMNEXA is built with a deliberate preference for boring, mainstream technology. The project
resists the introduction of new infrastructure — microservices, message brokers, caches, queues,
search engines, service meshes, orchestration platforms — until there is a measured problem that
requires them.

Without a gate, infrastructure creeps in through well-intentioned but premature optimization:
"we might need Redis for caching," "Kafka for events," "Kubernetes for scale." Each of these adds
operational overhead, failure modes, and cost before any benefit is realised.

## Decision

**New infrastructure requires an ADR before adoption.** Any proposal to introduce infrastructure
that is not already in the approved stack must be documented as an ADR, including:

1. The problem being solved and the evidence that it is real (not hypothetical).
2. Why the existing stack cannot solve it.
3. At least one alternative considered.
4. The operational cost of the new infrastructure.
5. The exit strategy if the infrastructure proves unnecessary or problematic.

This applies to:

- New runtime dependencies (databases, caches, queues, search engines, message brokers).
- Orchestration platforms (Kubernetes, ECS, etc.).
- Infrastructure-as-code tools beyond what is already committed.
- Any service that runs as a separate process outside the approved container stack.

## Consequences

**Positive:**

- Infrastructure is introduced deliberately and with justification, not by drift.
- Every infrastructure decision is recorded with its rationale for future reference.
- The operational surface area grows slowly and intentionally.
- Alternatives are explicitly considered and documented.

**Negative:**

- Introducing new infrastructure requires upfront documentation and approval, slowing ad-hoc
  experimentation. This is intentional — infrastructure should be hard to add, not hard to remove.

## Alternatives considered

- **Allow infrastructure decisions in pull-request discussions only.** Rejected — PR discussions are
  ephemeral and hard to rediscover; an ADR is a permanent, discoverable record.
- **Allow infrastructure at the phase level without a separate ADR.** Rejected — phases can be
  approved without the infrastructure trade-off being fully evaluated; the ADR makes the trade-off
  explicit.
