# Getting Started

**Status:** M0. The repository is documentation-only. There is nothing to install and nothing to run
yet, and that is intentional.

---

## 1. What exists today

```
Omnexa-/
├─ README.md                    project entry point
├─ CONTRIBUTING.md              contribution and development rules
├─ .gitignore                   ignore rules (Node-oriented; hardened in M1)
├─ docs/
│  ├─ architecture/             how the system is designed and why
│  ├─ development/              this document set
│  ├─ security/                 binding security rules
│  └─ adr/                      decision log
└─ ai/                          local AI artifacts — never tracked by Git
```

**There is no application code, no dependency manifest, no database and no build.** If you are looking
for something to run, there isn't one yet — the next milestone creates it.

---

## 2. What to do in M0

You are here to agree the design, not to write code.

1. **Read the architecture**, starting with
   [`../architecture/system-overview.md`](../architecture/system-overview.md).
2. **Read the roadmap** — [`../architecture/roadmap-and-definition-of-done.md`](../architecture/roadmap-and-definition-of-done.md) —
   to see what is built when and what "done" means for each milestone.
3. **Read the decision log** — [`../adr/README.md`](../adr/README.md) — for the reasoning behind the
   structure. If a decision looks wrong, this is the moment to challenge it; changing a decision now
   is cheap and changing it in M8 is not.
4. **Confirm M0 is complete** and give explicit approval to begin M1.

No setup is required to do any of the above.

---

## 3. Prerequisites for later milestones

Recorded here so the M1 environment work is grounded in what is actually installed. Detailed
environment notes and their consequences are in [environment.md](environment.md).

| Requirement | Purpose | Milestone |
|---|---|---|
| Windows 11 | Current development OS | Present |
| Git and Git LFS | Version control and large-artifact handling | Present |
| Docker with a running daemon | Canonical application runtime | **Needs work — see below** |
| PostgreSQL | All environments; runs in a container | Containerised in M2 |
| Python 3.12 in a Linux container | Canonical backend runtime | Container image |
| Node.js and npm | Frontend toolchain | Present |
| A code editor | Development | Present |

Two environment items require attention before M2 and are M1 tasks:

1. **The container runtime is installed but its daemon is not reachable, and its data root must be
   relocated away from the system drive**, which does not have the free space for container images.
2. **The host Python is newer than the canonical application runtime.** The host install is for
   tooling only; the application runs inside a container on the pinned version (ADR-0002).

Neither is optional. Both are prerequisites for a reproducible development environment.

---

## 4. Repository hygiene rules

These apply from now on, and tighten in M1.

| Rule | Reason |
|---|---|
| **Nothing under `ai/` is ever committed** | It holds model weights, datasets, checkpoints and virtual environments |
| **No `.env` file is ever committed** | Only `.env.example` documents configuration keys |
| **No secret enters the repository** | Including temporarily, including in a test |
| **No large binary enters the repository without LFS rules** | A committed model file is effectively permanent |
| **No generated artifact is committed** beyond generated API contracts | Build output, caches and coverage reports are disposable |

---

## 5. How a change is made

The short version; the full process is in [workflow.md](workflow.md) and
[`../../CONTRIBUTING.md`](../../CONTRIBUTING.md).

```
confirm the milestone is approved
        │
read the architecture docs and the relevant ADRs
        │
read every file that will be touched
        │
state the scope: what changes, which files, which dependencies
        │
implement the smallest complete increment
        │
run the full test suite · lint · type checks
        │
verify the behaviour at runtime, not only in tests
        │
review the security implications
        │
update documentation; add an ADR if a decision was made
        │
produce a concise completion report · STOP for approval
```

---

## 6. Common first-time confusions

**"Where is the code?"** Not written yet. M0 is deliberately documentation-first so that boundaries
exist before anything depends on them.

**"Can I just start building the API?"** No. M1 establishes the ignore, LFS, configuration and CI
foundations and M2 establishes the conventions every later phase copies. Starting the API now means
building on an unprotected repository and an unverified runtime.

**"Why is there so much documentation for an empty repository?"** Because the decisions in it —
provider abstraction, tenancy from day one, migration policy, security posture — are the expensive ones
to change later, and this is the cheapest possible moment to fix them.

**"Why isn't there a Docker Compose file?"** It is an M2 deliverable. M1 first ensures the container
runtime is actually operational and not filling the system drive.

**"Why does the ignore file still look Node-oriented?"** Because hardening it is M1's first task and it
has not run yet. See the hygiene rules in §4 — they apply regardless.

---

## 7. What this document does not cover

- Machine details and constraints → [environment.md](environment.md)
- The full change process → [workflow.md](workflow.md)
- Configuration and secrets → [environment-variables.md](environment-variables.md)
- Milestone contents → [`../architecture/roadmap-and-definition-of-done.md`](../architecture/roadmap-and-definition-of-done.md)
