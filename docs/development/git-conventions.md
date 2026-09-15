# Git Conventions

**Status:** M0 — governance. These conventions bind every commit from now on.

The repository is the project's permanent record. A commit history that explains **why** changes were
made is worth more than a tidy-looking one that only lists what changed.

---

## 1. Branches

| Branch | Purpose | Rules |
|---|---|---|
| `main` | The single integration branch and the source of truth | Never force-pushed. Never rewritten. Always in a state that has passed its gates |
| `feat/<scope>` | A feature within an approved milestone | Short-lived; merged when the milestone's work is verified |
| `fix/<scope>` | A bug fix | Short-lived |
| `docs/<scope>` | Documentation-only work | Short-lived |
| `chore/<scope>` | Tooling, configuration, dependency updates | Short-lived |
| `adr/<slug>` | An architecture decision proposal | Used when a decision needs review before implementation |

**Rules:**

- **Short-lived branches**, merged back promptly. A long-lived divergent branch is a merge conflict
  waiting to happen and a decision that has not been reviewed.
- **One concern per branch.** A branch does not contain a feature and an unrelated refactor.
- **`main` is never rewritten.** No force-push, no rebase of published history.
- **Delete a branch after merge.** A stale branch implies in-progress work that is not in progress.

---

## 2. Commits

### 2.1 Format — Conventional Commits

```
<type>(<scope>): <subject>

<body — why, not what>

<footers>
```

| Type | Use |
|---|---|
| `feat` | A new capability |
| `fix` | A bug fix |
| `refactor` | A behavioural no-op change to structure |
| `perf` | A change made to improve performance, with the measurement |
| `test` | Tests only |
| `docs` | Documentation only |
| `build` | Build system, container, dependency manifest |
| `ci` | CI configuration |
| `chore` | Routine maintenance not covered above |
| `revert` | Reverting a previous commit |

**Scope** is the domain or area affected: `gateway`, `conversations`, `identity`, `seo`, `infra`, `docs`.

**Subject** is imperative, lowercase, no trailing period, and completes the sentence
"this commit will…".

### 2.2 Body

The body explains **why**. What changed is visible in the diff.

```
feat(gateway): map provider errors into a closed error set

Provider exceptions were reaching callers, which meant every consumer had to
know which provider was configured in order to handle failures. Mapping them
into a fixed set lets callers handle failures uniformly and lets routing
decide retries without vendor knowledge.

Refs: ADR-0008
```

### 2.3 Footers

| Footer | Use |
|---|---|
| `Refs: ADR-NNNN` | The commit implements or relates to a decision |
| `BREAKING CHANGE: …` | The change breaks an existing contract |
| `Fixes: #NN` | Closes an issue, where issues are used |

### 2.4 Rules

- **One logical change per commit.** A commit that fixes a bug and reformats a file is two commits.
- **Every commit builds and its tests pass**, or the commit message says explicitly that it does not
  and why.
- **No "wip", "temp", "fixes", "stuff"** as a subject.
- **No secrets, no artifacts, no generated output, no `.env`** in any commit, at any time.
- **Never amend a commit that has been pushed** to a shared branch.

---

## 3. What must never be committed

This list is enforced by ignore rules, large-file rules and CI secret scanning — but every one of these
has been committed by someone, somewhere, deliberately believing it was temporary.

| Never committed | Reason |
|---|---|
| Secrets, keys, tokens, passwords, connection strings | Permanent in history; requires rotation to fix |
| `.env` files | Only the documented example file is committed |
| Model weights, checkpoints, datasets | Repository becomes unusable |
| Virtual environments | Machine-specific and enormous |
| Test coverage output and build artifacts | Generated, disposable |
| Local database files | Are not a source of truth |
| Local editor and OS clutter | Not project content |
| Anything under `ai/` | Local AI artifacts by definition |
| Large binaries without large-file tracking rules | Effectively permanent |
| Commented-out code | Version control already remembers it |

**Rule:** a secret that reaches a commit is compromised. Removing it in a later commit does not remove
it from history, and rotation is the only remedy.

---

## 4. Merge strategy

- **Merges preserve history.** A feature is merged with a merge commit or a fast-forward, not squashed
  into a single opaque change, so the reasoning in individual commits survives.
- **A merge commit states what it integrates** when it is not obvious.
- **Conflicts are resolved by understanding both sides**, never by blindly taking one. A conflict
  resolution that discards someone's reasoning is how a fix disappears.
- **Rebasing is used only on unpublished local branches.** Published history is never rewritten.

---

## 5. Large files

- **Git LFS handles binary and model formats.** Tracking rules are established **before** the first
  such file can be staged — adding them afterwards requires rewriting history.
- **No large file enters the repository** without tracking rules in place.
- **Regular file size is bounded.** If a file is unusually large, it probably should not be committed.
- **A file committed to history is effectively permanent.** There is no cheap undo.

---

## 6. History hygiene

- **Do not commit commented-out code.** Delete it; version control remembers.
- **Do not commit generated files**, except the generated API contract, which is committed deliberately
  so contract drift is visible in review.
- **Do not commit a file you have not read.** An accidental binary, editor backup or log file is a
  permanent change.
- **Review the staged set before committing.** `git status` and `git diff --staged` are the last line of
  defence before a secret or an artifact reaches history.
- **A committed migration is immutable** (ADR-0015). Correcting it means adding a new migration.

---

## 7. Tags and releases

- **Releases are tagged** so a deployed artifact maps to an exact commit.
- **Tags are never moved or deleted.** A moved tag makes the deployment record a lie.
- **Tags are annotated**, with a message describing what is released.
- Versioning scheme is decided when the first release is prepared (Phase 33), not in advance.

---

## 8. The short version

1. **Conventional Commits**, imperative subject, **why** in the body.
2. **One logical change per commit.**
3. **`main` is never rewritten.**
4. **No secret, artifact or generated file is ever committed.**
5. **Large files require tracking rules first.**
6. **A committed migration is immutable.**

---

## 9. What this document does not cover

- The full change process → [workflow.md](workflow.md)
- Contribution and safety rules → [`../../CONTRIBUTING.md`](../../CONTRIBUTING.md)
- Migration policy → [`../architecture/database-strategy.md`](../architecture/database-strategy.md), §5
- Repository layout and ignore strategy → [`../architecture/repository-layout.md`](../architecture/repository-layout.md)
