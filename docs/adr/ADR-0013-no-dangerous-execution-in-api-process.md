# ADR-0013 — Dangerous Code Execution Happens Outside the API Process

**Status:** Accepted — M0

---

## Context

OMNEXA executes user-supplied code: a sandboxed code-execution runtime for AI agents, and later a
browser-sandbox runtime for computer-use capabilities. User-supplied code is fully untrusted — it
may contain exploits, infinite loops, network exfiltration attempts, or filesystem attacks.

If user code executes **inside** the API worker process, a single malicious payload can compromise
the entire API, access secrets, reach the database directly, or affect other tenants.

## Decision

**User-supplied code is never executed in the API process.** All dangerous execution happens in an
**isolated runtime** — a separate container or process, with strict controls.

Isolation controls:

| Control | Rule |
|---|---|
| Runtime | Separate container or process, never the API worker |
| Privileges | Non-root user, no Linux capabilities, dropped by default |
| Filesystem | Read-only root, ephemeral writable scratch, no host mounts |
| Network | Disabled by default; any egress is an explicit, narrow exception |
| Resources | CPU, memory, process count, file size, and wall-clock limits |
| Output | Captured with size limits; treated as untrusted data (ADR-0010) |
| Lifecycle | Ephemeral and destroyed after the run |
| Approval | Execution is a `write`-class action subject to normal permission checks |

The same isolation principle extends to all untrusted execution surfaces:

- Crawler fetchers run outside the API process.
- Browser sessions run in isolated runtimes with their own per-organisation profiles.
- Code execution in the sandbox uses the same isolation controls.

## Consequences

**Positive:**

- A compromised user code execution cannot reach the API process, its secrets, or the database.
- Resource limits prevent one tenant's code from starving another's.
- The API process has a reduced attack surface — it never executes untrusted code directly.
- Isolation is structural, not dependent on the code being well-behaved.

**Negative:**

- Inter-process communication adds latency and complexity compared to in-process execution.
- Container orchestration for sandboxes must be managed, even in development.
- Output must be copied back across the process boundary, which requires size limits.

## Alternatives considered

- **Execute user code in-process with restricted Python builtins.** Rejected — Python's
  sandboxing is not sufficient; `eval` and `exec` restrictions are well-known to be bypassable,
  and the GIL does not provide process isolation.
- **Use OS-level containers without resource limits.** Rejected — a runaway process can still
  exhaust host resources; limits are mandatory.
- **Run sandboxes on the host (not in containers).** Rejected — host-level isolation is weaker;
  a container with dropped capabilities is the baseline.
