# ADR-0025: Self-healing provider watchdog and diagnosis sub-agent

Status: accepted (2026-12-21, owner request: errors on opening
OMNEXA/OmniRoute should fix themselves automatically via sub-agents).

## Decision

- A background watchdog sub-agent probes the AI provider (OmniRoute
  by design, ADR-0024) every `SELF_HEALING_INTERVAL_SECONDS`
  (default 60s; `SELF_HEALING_ENABLED=false` disables).
- Failures are classified: unreachable, timeout, auth (401/403),
  no_model, rate_limited, server_error, not_configured, unknown.
- Safe automatic recovery only: retry with backoff on transient
  classes, circuit breaker with half-open probe in the gateway,
  fallback to another registered provider, runtime fallback to a
  model the gateway actually lists, clearing stale breaker state on
  recovery, resolving incidents when probes succeed again.
- Incidents persist in `self_healing_incidents` (migration 0028).
- A diagnosis sub-agent (config, database, provider probe, recent
  incidents) runs on app open (`GET /api/v1/self-healing/status`
  auto-checks first time), on demand
  (`POST /api/v1/self-healing/diagnose`), and its result is shown in
  the dashboard Self-Healing card instead of a silent 503.
  `/readyz` carries `error_class`, `owner_action`, `circuit_state`
  and `last_auto_fix` on the ai_provider check.

## Honest limits (owner actions, never faked)

Auto-fix cannot enter passwords/keys, finish OmniRoute onboarding,
connect an upstream provider, click Render, or buy a paid disk.
Those surface as exact owner actions in the API and UI banner with a
guidance link to the OmniRoute dashboard.
