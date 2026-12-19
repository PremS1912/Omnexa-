# ADR-0023 — Fine-tuning interfaces first, training hardware-gated

**Status:** Accepted — P27 (interfaces slice), pending owner sign-off
**Date:** 2026-12-19

## Context

Phase 27 (training / fine-tuning) was deferred: the recorded development
hardware (RTX 2060, 6 GB VRAM) cannot run LoRA/QLoRA, and training without
an evaluation harness produces a model that cannot be shown to be better
than what it replaced (`docs/architecture/local-ai-and-hardware.md` §8,
`docs/architecture/phase-dependencies.md`). Production and memory data must
never become training data without an explicit, separate, approved decision
(`docs/architecture/memory.md` §9). No model or dataset download is approved
(ADR-0018).

## Decision

Implement the feasible P27 slice now — interfaces, persistence and gates —
and keep actual training blocked until target GPU hardware exists and the
owner separately approves a training run:

1. **Dataset domain.** Tenant-scoped datasets and examples
   (instruction/response or messages). Consent provenance is mandatory:
   `source_type`, `consent_approved` and `consent_reference` are required,
   and `production`/`memory` sources additionally require
   `separate_consent_approved`. Examples are validated (non-empty, size
   caps, duplicate detection by content hash, secret-pattern rejection,
   PII-pattern warnings). Export produces deterministic JSONL with a
   train/validation split, example/split counts and a SHA-256 checksum.
2. **Eval harness.** Suites and cases (`exact`/`contains`/`regex` scoring),
   runs that score *supplied* candidate outputs deterministically (no live
   model call), pass-rate metrics with per-case results, and persisted
   baseline-vs-candidate comparisons (`win`/`loss`/`tie`).
3. **Adapter registry metadata.** Adapters link a registered base-model
   canonical id, dataset, eval run/comparison and version, with status
   `candidate`/`approved`/`rejected`/`promoted`. Promotion requires both a
   winning eval comparison against the baseline and explicit approval with
   a reference; either gate missing blocks promotion with a typed error.
4. **Training job records.** State machine
   `draft → pending_approval → approved → queued → blocked_hardware /
   cancelled / failed`. Approval is explicit. Starting an approved job
   checks `TRAINING_ENABLED` (default `false`) and `required_vram_gb`
   against `TRAINING_AVAILABLE_VRAM_GB` (default `6`, the recorded RTX
   2060); when the gate fails the job lands in `blocked_hardware` with a
   clear reason stating no training was run. Even if the gate passes, this
   slice ships no executor, so the job stays `queued` — it never reports a
   fake training success.
5. **Audit.** Dataset/export, eval, adapter and training-job transitions
   write admin audit records and structured logs.

No new infrastructure or dependency is introduced (ADR-0016); persistence is
PostgreSQL via migration `0021`, tenant isolation is at the query layer
(ADR-0004), and no weights, checkpoints or datasets enter Git (ADR-0018).

## Consequences

- The dataset format, eval harness and model/adapter registry specified as
  P27 prerequisites now exist and are tested deterministically with no
  network and no GPU.
- Actual fine-tuning remains blocked pending target GPU hardware, an
  executor design (isolated from the API process, ADR-0013), and explicit
  owner approval for any model/dataset download and training run.
- A model is not adopted without a measured eval win over the baseline
  plus explicit approval — enforced in code, not just documented.
