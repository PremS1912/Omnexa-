# Self-healing runbook

## What runs automatically

- Watchdog probes OmniRoute `GET /models` every 60s
  (`SELF_HEALING_INTERVAL_SECONDS`), retries transient failures with
  backoff, opens a circuit breaker after repeated failures and
  half-open probes after cooldown, falls back to another registered
  provider / a listed model, clears stale state on recovery.
- Incidents: `GET /api/v1/self-healing/incidents` (auth).
- Status/diagnosis: `GET /api/v1/self-healing/status`,
  `POST /api/v1/self-healing/diagnose` (auth). Dashboard shows the
  Self-Healing card with last auto-fix and any owner action.

## Error class -> action

| Class | Auto-fix | Owner action |
|---|---|---|
| unreachable/timeout/5xx/429 | retry, breaker, probe | check Render service awake; paid disk stops resets |
| auth | none (never guesses keys) | create gateway key in OmniRoute dashboard, paste `OMNIROUTE_API_KEY` in Render omnexa-api, redeploy |
| no_model | none | finish onboarding, connect a free provider in OmniRoute |
| not_configured | none | set `AI_PROVIDER`/`OMNIROUTE_BASE_URL`/`OMNIROUTE_API_KEY` in Render, redeploy |

## Disable

`SELF_HEALING_ENABLED=false` stops the background watchdog; status
and diagnosis endpoints still work on demand.
