# Development Environment

**Status:** M0 — this document records the environment as observed, and the consequences for how the
project is built. It is the reference for the M1 environment work.
---

## 1. Development machine as observed

| Component | Observed | Consequence |
|---|---|---|
| Operating system | Windows 11 | Development host. Deployment target is Linux — portability must be verified, not assumed |
| CPU | 16 logical cores | No constraint |
| RAM | 47.9 GB | No constraint for a modular monolith |
| GPU | NVIDIA GeForce RTX 2060, 6 GB VRAM | Cannot host meaningful local models. See [`../architecture/local-ai-and-hardware.md`](../architecture/local-ai-and-hardware.md) |
| GPU driver / CUDA | Driver 610.74, CUDA UMD 13.3 | Driver-level use only; not a training platform |
| Python (host) | 3.14.7, plus a 3.15 release candidate | **Newer than the canonical runtime.** Host Python is tooling-only (ADR-0002) |
| Python (virtualenv) | `ai/venvs/base`, 3.14.7, no packages installed | A local artifact. Never tracked by Git |
| Node.js / npm | v24.19.0 / 11.17.0 | Suitable for the frontend toolchain |
| Docker CLI | Installed | Usable only once the daemon is running |
| Docker daemon | **Not reachable** at M0 | Must be resolved before M2 |
| Docker Desktop path | Not at the conventional install location | Locate or repair the installation during M1 |
| WSL2 | Version 2; `docker-desktop` distribution only | No general-purpose Linux distribution yet |
| Git / Git LFS | Installed | Ignore and LFS hardening is an M1 task |
| PostgreSQL client | Not installed | Expected — PostgreSQL runs in a container |
| Free space, system drive | **Limited** | Insufficient headroom for container images and large artifacts |
| Free space, project drive | Substantially larger | Container data root and AI artifacts belong here |

---

## 2. Consequences for the build

These observations are not trivia; each one changes how the project is built.

### 2.1 The host Python is not the application runtime

The host Python is newer than the version the application targets. Newer Python means fewer third-party
packages have published compatible builds, which shows up as installation failures that look like
dependency bugs and are actually a runtime mismatch.

**Therefore:**

- The **canonical application runtime is a pinned Python version inside a Linux container** (ADR-0002).
- The host Python is used only for lightweight, repository-local tooling.
- The version is pinned exactly and the same version is used by development, test and production.
- "It works on my machine's Python" is not evidence.

### 2.2 The container runtime must be fixed and relocated first

In a container-first project this is the development environment. Two things must be true before M2:
the daemon must be reachable, and its storage must not live on the system drive, which does not have
the space.

**Therefore, as M1 tasks:**

1. Locate or repair the container runtime installation and confirm the daemon starts and stays running.
2. Relocate the container data root to a drive with real headroom, **before** the first image is
   pulled. Moving it afterwards means re-pulling everything.
3. Confirm the daemon starts automatically, so a reboot does not silently break the environment.
4. Record the resulting configuration in this document.

### 2.3 The GPU is not part of the development path

The available VRAM cannot serve or train a meaningful model.

**Therefore:**

- Development uses a deterministic fake provider and, where real behaviour is needed, one cloud
  provider.
- **No phase may require a GPU to be developed or tested.**
- Local models are limited to a small model for adapter verification, subject to explicit approval
  (ADR-0018).

### 2.4 Single-machine development means single-machine discipline

There is no CI-only safety net and no second developer to notice a mistake.

**Therefore:**

- The repository's ignore and LFS rules are the primary defence against committing artifacts, and they
  are hardened before any dependency is installed.
- CI is established early (M1) precisely because no one else will catch what it catches.
- A clean checkout must work from scratch, tested deliberately rather than assumed.

### 2.5 Windows development, Linux deployment

Case sensitivity, path separators, line endings and shell availability differ.

**Therefore:**

- Application code uses standard-library path handling, never string concatenation.
- File references use exact casing.
- Line endings are normalised by repository configuration.
- The container is the deployment truth; the host filesystem is not part of the deployment contract.

---

## 3. Required tooling and its purpose

| Tool | Purpose | Status |
|---|---|---|
| Git | Version control | Present |
| Git LFS | Large-artifact handling for AI files | Installed; rules are an M1 task |
| Container runtime | Canonical runtime for the application and database | **Needs repair and relocation** |
| Node.js and npm | Frontend toolchain | Present |
| A code editor | Development | Present |
| Database client | Optional convenience; the application connects through its own driver | Not installed; optional |

Tooling is not installed speculatively. A tool is added when the milestone that needs it begins.

---

## 4. Configuration separation

| Environment | Purpose | Data |
|---|---|---|
| Development | Local work | Synthetic |
| Test | Automated suites | Synthetic, disposable |
| Staging | Production-shaped verification | Synthetic, production-like volume |
| Production | Real users | Real |

**Rules:** configuration comes from environment variables through one typed settings object; secrets
have no default value; production data never enters development or test; and environment-specific
values never appear as literals in application code. See
[environment-variables.md](environment-variables.md).

---

## 5. What M1 must produce

For reference when M1 begins:

1. An operational, correctly relocated container runtime.
2. Repository ignore rules covering Python, virtual environments, caches, databases, build output and
   everything under `ai/`.
3. Large-file tracking rules for model and binary formats, in place **before** any such file can be
   staged.
4. Editor and line-ending configuration.
5. Build-context exclusions so `ai/`, virtual environments and local configuration never enter an image.
6. A documented configuration-keys file with placeholders and no real values.
7. A CI pipeline running lint, format, type check, tests, secret scan and container build.
8. A bootstrap script that gets a clean checkout to a working state.
9. An updated version of this document reflecting the final state.

---

## 6. What this document does not cover

- Local setup steps → [getting-started.md](getting-started.md)
- The change process → [workflow.md](workflow.md)
- Configuration keys and secret rules → [environment-variables.md](environment-variables.md)
- Local model and hardware strategy → [`../architecture/local-ai-and-hardware.md`](../architecture/local-ai-and-hardware.md)
- Deployment environments → [`../architecture/deployment-architecture.md`](../architecture/deployment-architecture.md)
