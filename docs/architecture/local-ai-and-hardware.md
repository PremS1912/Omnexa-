# Local AI and Hardware Strategy

**Status:** M0 — governance. Local AI is Phase 26 and is deliberately limited. No model is downloaded
without explicit approval (ADR-0018).

---

## 1. Recorded hardware

| Component | Observed at M0 |
|---|---|
| Operating system | Windows 11 |
| CPU | 16 logical cores |
| RAM | 47.9 GB |
| GPU | NVIDIA GeForce RTX 2060 |
| VRAM | **6 GB** |
| GPU driver | 610.74 |
| CUDA (driver level) | 13.3 |
| Free space, system drive | Limited — insufficient headroom for large model files or container images |
| Free space, project drive | Substantially larger |

**The development machine is not the target AI inference machine.** It is the machine the application
is written and tested on.

---

## 2. What the current hardware can and cannot do

| Capability | Feasible | Notes |
|---|---|---|
| Developing against cloud models | Yes, fully | The primary development path from Phase 5 |
| Developing against the deterministic fake | Yes, fully | The default in tests |
| Ollama with a small (3B-class) quantised model | Yes, for smoke tests | Fits in 6 GB with a limited context window |
| 7B–8B quantised inference | Marginal | Requires near-total VRAM headroom; expect CPU spill and poor latency |
| 13B or larger | No | Does not fit |
| vLLM with meaningful throughput | No | No headroom; the Windows path is also poor |
| LoRA or QLoRA fine-tuning | No | Insufficient VRAM for meaningful training |
| Multi-GPU inference | No | Single consumer GPU |
| Serving concurrent inference for real users | No | Not a serving platform |

Recording this prevents a recurring failure: designing features that assume local inference the
hardware cannot deliver.

---

## 3. Strategy

Six principles govern local AI.

1. **The provider abstraction is the entire local-AI plan.** No application code knows whether a model
   is local or remote. Switching is configuration (ADR-0008).
2. **Local models are for development verification, not for serving users.** A small local model proves
   the adapter works; it does not become the product's default.
3. **GPU availability is never a prerequisite for development.** The application must be fully
   developable and testable with no GPU at all.
4. **The future Linux/GPU target is reached by adding adapters and configuration**, not by rewriting
   application code.
5. **Downloads are approved, bounded and recorded.** No model, dataset or weight file is fetched
   without explicit approval, and none enters Git (ADR-0018).
6. **Fine-tuning is interfaces and documentation only** until a target machine exists and an evaluation
   harness has been designed.

---

## 4. Development pathway without local models

This is the default and it must always work.

| Need | Approach |
|---|---|
| Functional development | The deterministic fake adapter |
| Real provider behaviour | One cloud provider, configured by role |
| Streaming verification | The fake plus the configured cloud provider |
| Embeddings | The `embedding` role against a cloud provider |
| Cost control | Test suite uses the fake; live calls are opt-in and budget-capped |

A developer with no GPU and no local models must be able to complete every phase. If a phase cannot be
developed this way, it is designed wrong.

---

## 5. Local model pathway (Phase 26)

| Step | Requirement |
|---|---|
| Adapter | An Ollama adapter implementing the same interface as every other adapter |
| Model | A small (3B-class) quantised model, downloaded **only with explicit owner approval** |
| Purpose | Verify the adapter contract, streaming, cancellation and error mapping against a genuinely local runtime |
| Scope | Development smoke testing. Not a production default |
| Storage | Under `ai/models/` with LFS and Git-ignore rules in place |
| Verification | The same shared adapter contract test suite that every other adapter passes |

**Rules:** no production feature is dependent on a local model being present; a missing local model
degrades to a clear configuration error, not a crash; and model files never enter Git.

---

## 6. Future GPU infrastructure

The intended future environment differs substantially from the current machine: Linux, substantially
more VRAM, a current CUDA toolchain, and the ability to serve inference rather than merely load a
model.

**Prepared now, built later:**

| Concern | Prepared now as |
|---|---|
| Multiple providers running side by side | Provider registry keyed by name |
| Model routing between local and cloud | Logical roles plus routing configuration (Phase 25) |
| Privacy-driven local routing | Routing policy explicitly able to pin a role to local |
| Serving inference | The OpenAI-compatible adapter shape, which vLLM also speaks |
| Model registry and versions | Adapter reports the models it serves, with metadata |
| Benchmarks and evaluation | A documentation and interface commitment (Phase 27) |

**Not prepared now, deliberately:** CUDA-specific code paths, GPU scheduling, multi-GPU sharding,
quantisation pipelines, inference server tuning. None of these can be designed honestly without the
target hardware.

---

## 7. Disk and artifact discipline

| Rule | Detail |
|---|---|
| All AI artifacts live under `ai/` | Models, datasets, checkpoints, reports, virtual environments |
| `ai/` is never tracked by Git | Enforced by ignore rules and LFS rules |
| `ai/` is excluded from build contexts | Container images never contain model weights |
| Container data root is relocated | Docker storage does not consume the system drive |
| Downloads are bounded | Size is known before download where possible |
| Cleanup is deliberate | Large artifacts are removed only with approval |

---

## 8. Fine-tuning (Phase 27) — interfaces implemented, training blocked

Implemented 19 December 2026 on owner approval, pending owner sign-off
(ADR-0023): the feasible slice only. **No training has run, and none can
run on the recorded hardware.**

| Aspect | Position |
|---|---|
| Current capability | Dataset domain with consent provenance + validated JSONL export, deterministic eval harness (supplied outputs, no live model call), adapter registry metadata with promotion gate, training-job records/state machine |
| Hardware | Insufficient — RTX 2060, 6 GB VRAM; LoRA/QLoRA not feasible |
| Gate | `TRAINING_ENABLED` defaults to `false`; starting an approved job lands in `blocked_hardware` with a clear reason (also when `required_vram_gb` exceeds `TRAINING_AVAILABLE_VRAM_GB`, default 6). No fake training success |
| Prohibition | No training run is started automatically or by default; no model/dataset downloads |
| Data | Production/memory data is never training data without an explicit, separate, approved decision — enforced by consent fields on every dataset |
| Evaluation | Adapter promotion requires a winning eval comparison against the baseline plus explicit approval — enforced in code |

Actual training remains blocked pending target GPU hardware, an executor
design isolated from the API process, and explicit owner approval.

---

## 9. What this document does not cover

- Provider interfaces and roles → [ai-gateway.md](ai-gateway.md)
- Model routing policy → Phase 25
- Configuration keys for providers → [../development/environment-variables.md](../development/environment-variables.md)
- Repository ignore and LFS rules → M1 implementation
- Storage and retention of artifacts → [database-strategy.md](database-strategy.md), §9
