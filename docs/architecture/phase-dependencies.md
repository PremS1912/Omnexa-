# Phase Dependency Graph

**Status:** M0 — governance. This document defines **what must exist before what**. It is the
authority for phase ordering; a phase is never started before its dependencies are done and approved.

---

## 1. Why dependencies are explicit

OMNEXA has thirty-seven numbered phases. Implementing them in numeric order is not the same as
implementing them in a **valid** order. Several phases are cross-cutting (they have no single
"before" and continue for the life of the project), and several later phases build directly on
non-adjacent earlier ones.

Recording the graph prevents three specific failures:

1. Building a consumer before its dependency, forcing a rewrite when the dependency lands.
2. Building infrastructure before the workloads that justify it.
3. Starting a "capability" phase before the foundations (security, tenancy, observability) that make
   it safe.

---

## 2. Layer map

```
L0  GOVERNANCE
    P0  Governance & documentation
        └── gates every other phase

L1  FOUNDATION
    P1  Development foundation  ◄── P0

L2  PLATFORM
    P2  Core platform           ◄── P1
    P28 Observability           ◄── P2   (starts here, never ends)
    P29 Security                ◄── P2, P3 (starts here, never ends)
    P31 Testing                 ◄── P0   (starts here, never ends)
    P32 CI/CD                   ◄── P1, P31

L3  IDENTITY
    P3  Authentication & authorization ◄── P2

L4  CONVERSATION
    P4  Conversation & chat engine     ◄── P3

L5  MODEL ACCESS
    P5  AI Gateway & model abstraction ◄── P2, P4
    P6  Streaming                      ◄── P4, P5
    P25 Model routing                  ◄── P5, P28
    P26 Local AI infrastructure        ◄── P5
    P27 Training / fine-tuning         ◄── P26, P7  (DEFERRED)

L6  KNOWLEDGE
    P7  File & document intelligence   ◄── P2, P3
    P8  RAG & knowledge system         ◄── P7, P5
    P9  Memory system                  ◄── P4, P8

L7  ACTION
    P10 Tool system                    ◄── P5, P3, P29
    P11 Web search & research          ◄── P10, P7
    P12 Code execution                 ◄── P10, P29
    P13 Agent engine                   ◄── P10, P9, P5
    P14 Multi-agent orchestration      ◄── P13 (implemented 2026-12-19, pending approval)

L8  EXTERNAL SYSTEMS
    P15 Browser & computer use         ◄── P12, P10, P29
    P16 Integration platform           ◄── P3, P10
    P17 Salesforce & Certinia PSA      ◄── P16

L9  INTELLIGENCE
    P18 SEO intelligence               ◄── P7, P11
    P19 Search Console & data sources  ◄── P18, P16
    P20 Competitor & market intel.     ◄── P18, P19, P11
    P21 Trend intelligence             ◄── P11, P20
    P22 Daily opportunity engine       ◄── P18, P20, P21
    P23 Content intelligence           ◄── P8, P22

L10 AUTOMATION & PLATFORM MANAGEMENT
    P24 Workflow automation            ◄── P10, P13, P16
    P35 Admin & platform management    ◄── P3, P16, P25, P28

L11 DELIVERY & CONVERGENCE
    P30 Performance & scalability      ◄── P2, P28
    P33 Production deployment          ◄── P29, P30, P32
    P34 Platform UX                    ◄── P4 (then continuously)
    P36 Final intelligence layer       ◄── P13, P16, P18–P25
```

---

## 3. Critical path

```
P0 ─► P1 ─► P2 ─► P3 ─► P4 ─► P5 ─► P6 ─► P10 ─► P13 ─► P16 ─► P18 ─► P22 ─► P36
      ▲      ▲      ▲      ▲      ▲      ▲       ▲       ▲       ▲       ▲
      │      │      │      │      │      │       │       │       │       │
   governance foundation  identity conversation model tools  agents integrations SEO  opportunity
```

Every milestone in
[roadmap-and-definition-of-done.md](roadmap-and-definition-of-done.md) is a contiguous run of this
path plus its cross-cutting obligations. A delay on the critical path delays everything downstream;
work off the critical path (P23, P24, P35) can proceed in parallel **only** when its own
dependencies are satisfied.

---

## 4. Cross-cutting concerns

These three phases have no completion point. They begin at the phase noted and apply to every
subsequent phase. A phase is not done if it violates them.

| Concern | Starts at | Applies to |
|---|---|---|
| **P28 Observability** | P2 | Every request, model call, tool call, job and agent step emits a structured record |
| **P29 Security** | P2, hardened at P3 | Every boundary crossing, endpoint, integration, agent action and file |
| **P31 Testing** | P0 (standards), P2 (harness) | Every behaviour added by every phase |

A fourth obligation is **documentation**: every phase updates the documents it invalidates, in the
same change. That obligation is defined in
[../development/workflow.md](../development/workflow.md).

---

## 5. Soft dependencies and parallelisable work

Dependencies above are **hard** unless listed here. Soft dependencies may be worked on in any order
within a milestone, provided their own hard dependencies are met.

| Phase | May proceed in parallel with |
|---|---|
| P23 Content intelligence | P24 Workflow automation (both depend on earlier intelligence phases) |
| P28 Observability | Any phase — instrumentation is added as features land |
| P31 Testing | Any phase — tests are written with the behaviour |
| P34 Platform UX | Any phase from P4 onward — UI grows per capability |
| P35 Admin | P30, P33 (independent surfaces over existing domains) |

---

## 6. Deferred phases

Deferred phases are **documented and designed, not built**. Each is held back for a stated reason,
not for lack of interest.

| Phase | Reason for deferral | Precondition to start |
|---|---|---|
| **P14 Multi-agent orchestration** | Autonomous multi-agent behaviour multiplies failure modes. Single-agent runs must first be budget-safe, observable and fully audited | P13 complete, with budget enforcement, run resumption and audit trail proven |
| **P27 Training / fine-tuning** | The current GPU cannot train anything meaningful, and training without an evaluation harness produces unmeasurable models | P26 complete; target GPU hardware available; dataset format, evaluation harness and model registry specified |
| **P26 Local AI infrastructure** | Limited to a small local model adapter for smoke testing. Broad local inference requires hardware this machine does not have | P5 complete; explicit owner approval for any model download |

---

## 7. Hard rules derived from this graph

1. **No phase starts without its dependencies complete and approved.**
2. **No phase starts without the previous milestone approved.**
3. **Cross-cutting obligations cannot be deferred** to "a later hardening phase" — security and
   observability gaps compound.
4. **Deferred phases are never partially implemented.** A stub that half-implements multi-agent
   orchestration is worse than no code at all.
5. **Reordering requires a recorded decision.** If a dependency turns out to be wrong, the graph is
   corrected with a rationale — silently working around it is not acceptable.

---

## 8. What this document does not cover

- Milestones, phase contents and exit criteria → [roadmap-and-definition-of-done.md](roadmap-and-definition-of-done.md)
- Subsystem designs → the individual subsystem documents in [README.md](README.md)
- The rationale for individual architectural decisions → [../adr/](../adr/README.md)
