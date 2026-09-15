# Development Workflow

**Status:** M0 — governance. The process below binds every milestone from now on. Steps that require
tests, lint or type checks become executable in M2 when the toolchain exists.

---

## 1. The shape of a change

```
        APPROVAL GATE                    APPROVAL GATE
             │                                │
  milestone ─┴─ scope → read → implement → verify → review → document ─┴─ report → STOP
```

Two gates. Nothing begins without the first, and nothing is "done" without the second.
No milestone is bundled with another.

---

## 2. Before writing anything

| Step | Why |
|---|---|
| 1. Confirm the milestone is **approved** | Unapproved work is work that may be discarded |
| 2. Read the relevant architecture documents | They define the interfaces the change must respect |
| 3. Read the relevant ADRs | They record decisions already made; re-litigating them wastes the budget |
| 4. **Read every file that will be touched** | Interface, exports, callers and conventions come first |
| 5. State the scope explicitly: what changes, which files are created or modified, which dependencies are introduced | A scope stated in advance is the only way to know whether it was respected |
| 6. Check the phase dependency graph | The change's prerequisites must already exist |

**Rule:** if a file is going to be edited and has not been read, the edit is not ready to be made.
Guessing at a function signature is how working code gets broken.

---

## 3. Implement

| Rule | Detail |
|---|---|
| Smallest complete increment | A partial feature is not progress |
| One concern at a time | A bug fix does not also refactor |
| One focused change, then verify | Do not batch unrelated changes and hope |
| Preserve existing behaviour | Unless changing it is the point, and that is stated |
| No invented functionality | If it is not there, it does not exist |
| No speculative generality | Build for this phase, structure for the next |
| Follow the existing patterns | Prefer the shape already in the repository over a new one |
| No silent error suppression | Fixing a cause is the only correct fix for a failure |

**Never** delete code or files without stating why. **Never** leave a stub on a production path.

---

## 4. Verify

Verification is not "the code looks correct". A phase is done when its behaviour has been observed.

| Layer | Verification |
|---|---|
| Tests | The full suite passes, including the tests the change adds |
| Lint and format | Ruff clean; formatting applied, not debated |
| Types | `mypy` clean on changed Python; `tsc --noEmit` clean on changed TypeScript |
| Migrations | Apply from zero on a fresh database |
| API | Endpoints exercised against a running server, including failure paths |
| Frontend | Looks correct in a browser at desktop **and** mobile widths; interactive elements work |
| Integration | Is the new code reachable from the running system? A page in the router, an endpoint in the client, a job in the scheduler |
| Imports | Every import resolves to a real module with the exact exported name |

**Runtime verification is mandatory.** Tests passing while the page is blank is not done.

---

## 5. Review

| Area | Question |
|---|---|
| Scope | Does the diff match the stated scope — no more, no less? |
| Behaviour | Was anything working broken? |
| Boundaries | Does it respect domain boundaries, layer responsibilities and the module shape? |
| Tenancy | Is every tenant-scoped access scoped in the query? |
| Security | What trust boundaries does this touch, and what controls were added? |
| Secrets | Is any secret, credential or environment value present? |
| Errors | Are failures typed, mapped and free of internal detail? |
| Observability | Does new work emit a structured record where it should? |
| Cost | Does it call a paid provider in a loop, or without bounds? |
| Deletions | Is every deletion justified and stated? |

---

## 6. Document

Documentation moves **in the same change** as the code it describes. A follow-up documentation task is
a documentation task that does not happen.

| Change | Documentation |
|---|---|
| New behaviour or capability | The relevant architecture document |
| New or changed convention | The relevant development standard |
| New endpoint shape | Nothing manual — the contract is generated; verify no drift |
| A decision with alternatives | **An ADR** — see [`../adr/README.md`](../adr/README.md) |
| New configuration key | The configuration-keys file and [environment-variables.md](environment-variables.md) |
| New dependency | Justify it in the change; update the dependency manifest |
| A security posture change | [`../security/security-guidelines.md`](../security/security-guidelines.md) |
| A roadmap or DoD change | [`../architecture/roadmap-and-definition-of-done.md`](../architecture/roadmap-and-definition-of-done.md) |

**Rule:** if the documentation and the code disagree, the documentation is corrected in the same change —
never "noted for later".

---

## 7. Commit

Conventional Commits, one logical change per commit, messages that explain **why**. Full rules in
[git-conventions.md](git-conventions.md).

```
feat(gateway): add typed error mapping for a second provider adapter

Provider errors were leaking through as vendor exceptions, which would have
forced every caller to know which provider was configured. Mapping them into
the closed error set keeps callers provider-agnostic.

Refs: ADR-0008
```

---

## 8. Report and stop

A completion report is concise and factual:

1. **What changed** — in behaviour, not in files.
2. **Files created or modified** — a list.
3. **Dependencies introduced** — with justification, or "none".
4. **Test results** — what was run, and the outcome. Failures are reported as failures.
5. **Verification performed** — what was actually observed at runtime.
6. **Security review** — trust boundaries touched and controls added.
7. **Documentation and ADRs updated.**
8. **Known limitations** — stated plainly.
9. **Approval requested** for the next milestone.

Then **stop**. The next milestone does not begin until the owner approves.

---

## 9. Handling discoveries mid-milestone

Work always surfaces things that were not in the plan. The rule is uniform: **it does not expand the
milestone**.

| Discovery | Action |
|---|---|
| A bug in existing behaviour | Fix it if it blocks the milestone; otherwise record it and fix it as its own change |
| A missing prerequisite | Report it. The milestone may be blocked; the prerequisite is built as its own approved work |
| A better approach to something in scope | Adopt it; note it in the report |
| A better approach to something out of scope | Record it. Do not implement it |
| An architectural decision that must change | Propose it with a new ADR, get approval, then implement |

**Rule:** never silently work around a problem in the plan. Silent workarounds are how the documentation
and the code drift apart.

---

## 10. Anti-patterns

Explicitly prohibited. Each has a real cost attached.

| Anti-pattern | Cost |
|---|---|
| Starting work before approval | Discarded effort; unreviewed direction |
| Bundling milestones | No clean approval point; failures are ambiguous |
| Editing a file without reading it | Broken callers, duplicated logic, silent regressions |
| Passing tests as the definition of done | Green suite with a blank page |
| Deleting a failing test | The bug returns silently and permanently |
| Silently swallowing an exception | The bug returns with less information than before |
| Committing a secret "temporarily" | It is permanent in history |
| "Note for later" documentation | Never written |
| Partially implementing a deferred capability | An unreviewed execution path |
| Adding infrastructure without an ADR | Operationally expensive of unclear value |
| Optimising without measurement | Complexity with no benefit and a new failure mode |
| Reporting partial work as complete | The most damaging of all — it destroys the value of every other report |

---

## 11. What this document does not cover

- Commit and branch rules → [git-conventions.md](git-conventions.md)
- Code structure rules → [coding-standards.md](coding-standards.md)
- Test rules → [testing-standards.md](testing-standards.md)
- Contribution and safety rules → [`../../CONTRIBUTING.md`](../../CONTRIBUTING.md)
- Milestone contents and gates → [`../architecture/roadmap-and-definition-of-done.md`](../architecture/roadmap-and-definition-of-done.md)
