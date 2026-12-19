# ADR-0022 — Browser Automation Runs in an Isolated Runner Process, Disabled by Default

**Status:** Accepted — P15 (owner approved starting P15 on 19 December 2026;
implementation pending owner sign-off)

---

## Context

Phase 15 (browser & computer use) was deferred until the tool contract,
approval gates, sandbox isolation and SSRF protections were proven. The
`browser.*` tool namespace was reserved in
`docs/architecture/agents-and-tools.md`, and ADR-0013 already requires
browser sessions to run outside the API process. A browser is a large,
frequently-exploited runtime that executes untrusted web content; running
it in-process would put API secrets, the database connection and every
tenant's data within reach of a renderer compromise. Chromium/Playwright
are also large downloads, which ADR-0018 forbids without explicit approval.

## Decision

1. **No browser in the API process.** The API side holds only a driver
   abstraction (`domains/browser/driver.py`). The production driver
   (`SubprocessBrowserDriver`) spawns one isolated runner process per
   session (`python -m omnexa.domains.browser.runner`) and speaks
   newline-delimited JSON to it. Playwright is imported lazily **only**
   inside the runner; the API package import chain for the runner is kept
   free of config/secrets, and the runner environment is scrubbed (no
   database URL, tokens or provider keys cross the boundary).
2. **Disabled by default, fail-closed.** `BROWSER_ENABLED=false` unless an
   operator opts in. Disabled, unknown-driver, missing-Playwright and
   missing-Chromium states are explicit typed errors
   (`browser.disabled` / `browser.driver_unavailable`, HTTP 503) — never
   fake success. No Playwright dependency is added to the API package and
   no browser binary is downloaded by this phase; the runner image is
   where Playwright + Chromium are installed, as a deliberate deployment
   decision. A deterministic `FakeBrowserDriver` exists for tests and
   explicit non-production opt-in (`BROWSER_DRIVER=fake`); selecting it in
   production is a gated error.
3. **Ephemeral sessions.** One runner process serves exactly one session
   with a fresh browser context (no persistent profile, no host mounts);
   closing the session destroys the process. Sessions and every action
   are persisted (`browser_sessions`, `browser_actions`, migration 0020)
   with tenant isolation at the query layer (ADR-0004). The action row is
   the audit and approval record, including blocked/denied/failed
   attempts, which are committed before the error is returned.
4. **Allowlist + SSRF controls.** A session is created with an explicit
   host allowlist (exact or `*.domain`); an empty allowlist blocks all
   navigation, and an optional deployment ceiling
   (`BROWSER_ALLOWED_HOSTS`) bounds what sessions may allow. Navigation
   reuses the integrations executor's public-address resolution: only
   http(s) on ports 80/443, no embedded credentials, and every resolved
   address must be globally routable (loopback/private/link-local/
   metadata/multicast/reserved blocked, DNS-rebinding checked after
   resolution). The runner additionally aborts any sub-request whose host
   is outside the allowlist. Residual risk: Chromium resolves DNS itself,
   so address pinning is not possible the way it is for the HTTP executor;
   deployments must restrict runner egress at the network layer.
5. **Approval gates.** Read-only actions on an allowlisted session
   (`browser.navigate`, `browser.extract_text`, `browser.screenshot`,
   risk class `read`) execute directly. State-changing external actions
   (`browser.click`, `browser.type`, `browser.submit`,
   `browser.download`, risk class `external`) are recorded as
   `pending_approval` and execute only after an explicit per-invocation
   approve call; denial is recorded and prevents execution. Typed text is
   never persisted or audited (redacted, length only) — pending arguments
   are held in API-process memory, so an API restart makes approval fail
   explicitly rather than executing stale arguments. Page content returned
   by extraction/screenshot is untrusted data (ADR-0010).
6. **Existing tool contract.** The seven `browser.*` definitions follow
   the Phase 10 tool contract (schemas, risk class, approval flag) and
   can be registered in the tool registry
   (`POST /api/v1/browser/tools/register`). Generic tool execution refuses
   `browser.*` (`tool.requires_browser_session`, and the existing
   approval gate for external tools), so the session/approval flow cannot
   be bypassed. No new infrastructure beyond the runner process itself
   (ADR-0016): no broker, queue or external service.

## Consequences

**Positive:** a compromised renderer cannot reach API secrets or the
database; the feature is inert until an operator enables it and installs
the runner runtime; every action — including refusals — is auditable per
tenant; approval is per invocation with exact arguments shown (typed text
excepted, by design).

**Negative / follow-ups:** real Chromium was **not exercised** in this
phase's verification environment (Playwright/Chromium not installed, and
downloading them was out of scope per ADR-0018) — the Playwright runner
code is present and protocol-tested via the fake driver, but a deployment
must smoke-test it with a real browser before enabling. One process per
session costs memory per concurrent session; pooling, session TTL/reaping
of orphaned runners after an API restart, screenshot storage as blobs
(ADR-0012), standing approval grants, and frontend session visualisation
are follow-ups if measured need appears. Downloads return metadata + hash
only, never file contents or paths.

## Alternatives considered

- **In-process Playwright in the API worker.** Rejected — violates
  ADR-0013; renderer compromise would expose secrets and all tenants.
- **Adding Playwright as an API dependency and downloading Chromium now.**
  Rejected — large download without separate approval (ADR-0018), and it
  would still not be exercised meaningfully without a runner image.
- **A separate browser microservice with a broker/queue.** Rejected for
  now — new infrastructure without a measured problem (ADR-0016); the
  subprocess runner keeps the same isolation boundary and can be lifted
  into a container/service later without changing the API contract.
- **Standing approval for all browser actions in a session.** Rejected —
  approval is per invocation for external actions (security guidelines
  §1.8); a session allowlist is not an approval.

## Related

- `docs/architecture/agents-and-tools.md` §12 (browser tools — Phase 15)
- ADR-0004 (tenancy), ADR-0010 (untrusted content), ADR-0013 (isolation),
  ADR-0016 (no new infrastructure), ADR-0018 (no unapproved downloads)
