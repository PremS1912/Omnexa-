# ADR-0018 — No Large Model, Dataset or Weight File Is Downloaded Without Explicit Approval

**Status:** Accepted — M0

---

## Context

OMNEXA involves AI models, embeddings, datasets, and potentially large model weights. The
development machine has limited system-drive free space and a 6 GB VRAM consumer GPU that cannot
host meaningful local models. Uncontrolled downloads of large files have several risks:

1. **Disk exhaustion** — multi-gigabyte model weights can fill the system drive.
2. **Bandwidth and cost** — large downloads on a development connection are expensive and slow.
3. **Git repository bloat** — binary weights must never enter Git, even with LFS.
4. **Security surface** — downloaded models may contain malicious payloads.
5. **GPU infeasibility** — models that do not fit the 6 GB VRAM cannot run locally, and designing
   features that assume otherwise is a recurring waste.

## Decision

**No model, dataset, or weight file is downloaded without explicit owner approval.** This applies to
all local AI artifacts.

Rules:

- All AI artifacts live under `ai/` (models, datasets, checkpoints, reports, virtual environments).
- `ai/` is **never tracked by Git** — enforced by `.gitignore` and Git LFS rules (hardened in M1).
- `ai/` is **excluded from all build contexts** so container images never contain model weights.
- The Docker data root is relocated off the system drive to avoid disk exhaustion.
- Download size is known before download where possible (content-length check).
- Fine-tuning is interfaces and documentation only until a target machine exists and an evaluation
  harness has been designed (Phase 27).
- The deterministic fake adapter is the default in tests; live provider calls are opt-in and
  budget-capped.

## Consequences

**Positive:**

- The repository, CI, and build contexts never include large binaries.
- Disk and bandwidth are not consumed by unexpected downloads.
- Security is improved — no untrusted model payloads are fetched silently.
- The development machine's constraints (6 GB VRAM, limited system-drive space) are respected.

**Negative:**

- Developers cannot pull a model for quick experimentation without first getting approval. This is
  intentional — it prevents the recurring failure of designing features that assume local inference
  the hardware cannot deliver.

## Alternatives considered

- **Allow automatic downloads of small (<100 MB) models.** Rejected — even small model files can
  cause problems if downloaded unexpectedly, and the security review applies to any downloaded
  binary. A blanket rule is simpler and safer than a size-based exception.
- **Download only in CI, never on a developer machine.** Rejected — developers need to test against
  real models, but this must be an explicit, approved choice, not an automatic one.
- **Pin a default local model.** Rejected — no model is chosen or downloaded until a target
  machine exists and the choice is justified (Phase 26).
