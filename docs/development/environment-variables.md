# Environment Variables and Secrets

**Status:** P17 — the configuration mechanism and example file are current for the API, PostgreSQL-backed worker, and providers (GitHub, Slack, Salesforce, Certinia PSA). **No real value appears in this document, at any time.**

---

## 1. Rules

These are the rules that matter. Everything below is detail.

1. **One typed settings object.** Configuration is read once at startup into a validated settings
   object. Feature code reads settings, never the environment directly.
2. **Fail fast.** A missing or invalid required setting stops the process at boot, not at the first
   request that needs it.
3. **Secrets have no defaults.** A setting that holds a credential has no fallback value. A default
   would silently produce a working-but-wrong environment.
4. **Secrets are never committed.** Only the documented example file, with placeholders, is committed.
5. **Secrets are never logged.** Never in a log line, an error, an audit record, a stack trace or a
   model prompt.
6. **Secret material uses a dedicated type**, so accidental serialisation is impossible rather than
   merely discouraged.
7. **No environment-specific value in code.** Hostnames, ports, limits and timeouts are configuration.
8. **Environment differences are declared in one place**, not scattered through the codebase.

---

## 2. Where configuration lives

| Environment | Source | Contains |
|---|---|---|
| Development | A local `.env` file, Git-ignored | Synthetic values and development credentials |
| Test | Provided by the test harness | Disposable, synthetic, never the development values |
| Staging | The deployment's secret store | Real-shaped, non-production credentials |
| Production | The deployment's secret store or container secrets | Real credentials |

**Rule:** the same image is promoted between environments. Only the configuration differs. A setting
baked into an image is a setting that will be wrong somewhere.

---

## 3. Naming

| Rule | Example |
|---|---|
| Screaming snake case | `DATABASE_URL` |
| Grouped by area with a shared prefix | `DATABASE_`, `AI_`, `LOGGING_` |
| Secret-signalling suffix where the value is sensitive | `_SECRET`, `_KEY`, `_TOKEN`, `_PASSWORD` |
| Units in the name | `_SECONDS`, `_BYTES`, `_DAYS`, `_LIMIT` |
| Positive boolean form | `ENABLE_X`, never `DISABLE_X` |
| No environment name in the variable | `LOG_LEVEL`, never `DEV_LOG_LEVEL` |
| Settings field mirrors the variable in lowercase | `DATABASE_URL` → `database_url` |

---

## 4. Key areas

The areas below are the shape of the configuration. The concrete keys are added by the milestone that
introduces the capability, and are documented in the repository's example configuration file — the
authoritative list — not duplicated here where they would drift.

| Area | Purpose | Introduced |
|---|---|---|
| Application | Environment name, service name, log level, API version | M2 |
| Database | Connection target and pool sizing | M2 |
| HTTP | Host, port, CORS origins, body size limits, request timeout | M2 |
| Authentication | Token signing key, token lifetimes, password hashing parameters | M3 |
| AI providers | Per-role provider and model selection, timeouts, retry bounds, credentials | Phase 5 |
| Files | Storage location, size limits, allowed types, retention | Phase 7 |
| Embeddings | Embedding role, batch size, dimension | Phase 8 |
| Tools | Timeouts, concurrency limits, approval defaults | Phase 10 |
| Sandbox | Enable/acknowledge gate, CPU/memory/disk/wall-clock/process/file/output limits, jail dir, kernel-isolation requirement (`SANDBOX_*`; see docs/security/sandbox-isolation.md) | Phase 12 |
| Agents | Default budgets per dimension | Phase 13 |
| Integrations | Per-integration client credentials, callback URLs, execution limits, encryption key | P16 |
| Worker | Poll interval, lease duration, retry limit, instance identifier | P16 |
| Jobs | Scheduling intervals, batch sizes, concurrency | Phase 24 |
| Crawler | User agent, concurrency, default delay, crawl size limits, egress policy | Phase 18 |
| SEO & External Sources | Google Search Console and GA4 client credentials, redirect URIs, scopes | Phase 19 |
| Observability | Metrics and tracing endpoints, sampling | Phase 28 |

**Rule:** a key is documented when the capability that needs it is built, never pre-emptively. A
configuration file full of keys for unbuilt features is a configuration file nobody trusts.

---

## 5. Secret classes

| Class | Examples | Handling |
|---|---|---|
| Database credentials | Connection string, password | Secret type; never logged; never in an error |
| Token signing keys | JWT signing secret | Secret type; rotation supported; never logged |
| Provider credentials | Model provider API keys | Secret type; **never placed in a model prompt**; never logged |
| Integration credentials | OAuth client secrets, refresh tokens | Encrypted at rest, per organisation; never in logs, errors, audit records or model context |
| Encryption keys | Credential encryption key | Held outside the database it protects; never committed |
| Webhook signing secrets | Per-integration verification secret | Secret type; never returned by an API |

**Rules:**

- **A secret's value is never printed, even in development.** Debugging by printing a credential is how
  credentials end up in a screenshot or a shared terminal.
- **A secret is never echoed back by an API.** A configuration endpoint returns whether a value is set,
  never the value.
- **Rotation is a configuration change**, not a code change.
- **Revocation takes effect immediately**, with no cached credential surviving it.

---

## 6. Validation

Required settings are validated at startup, together, with a clear failure.

| Rule | Detail |
|---|---|
| Validated at boot | Not lazily at first use |
| All failures reported together | Not one per restart |
| Failure is fatal and explicit | The process stops and says which settings are wrong |
| Derived values are validated too | A URL is a URL; a duration is positive; a batch size is within bounds |
| Test configuration is validated | The test environment is not exempt from failing on bad configuration |
| Secrets are checked for presence, not echoed | The error names the missing setting, never its value |

---

## 7. Local development

```
.env                 Git-ignored, real development values, never committed
.env.example         committed, every key with a placeholder and a short description
```

| Rule | Detail |
|---|---|
| `.env` is never committed | Ignore rules and secret scanning both enforce this |
| `.env.example` is always current | A key added without updating the example is an incomplete change |
| The example contains no real values | Placeholders only — never a real key, even a revoked one |
| A new developer can start from the example | If they cannot, the example is incomplete |
| Development values are disposable | Nothing important depends on a specific development secret |

---

## 8. Adding a configuration key — the checklist

1. **Is it configuration or a constant?** A value that never varies by environment is a constant in
   code, not a setting.
2. **Does it already exist?** Prefer an existing setting over a near-duplicate.
3. **Is it a secret?** If so, it uses the secret type and has no default.
4. **Does it have units?** Put the unit in the name.
5. **What is the safe default**, if any? A secret has none.
6. **Is it validated at startup** with the other required settings?
7. **Is it added to the documented example file** with a description and a placeholder?
8. **Is it documented in the milestone's documentation** where a reader would look for it?
9. **Does anything log it?** If a value could be logged, it must be a secret type.
10. **Does the deployment need it?** If so, the deployment documentation lists it.

---

## 9. What never goes in configuration

| Never a setting | Why |
|---|---|
| A value that never varies | It is a constant; a setting suggests it can change |
| A secret with a fallback default | The default becomes the production value |
| A path to a per-environment file that must be hand-edited | Configuration comes from the environment |
| Duplicate ways to express the same setting | Two sources of truth disagree eventually |
| Business rules | Rules belong in code, where they are tested |
| Anything that requires reading the code to understand | A setting needs a description and a unit |

---

## 10. The short version

1. **One typed settings object, validated at boot, failing fast.**
2. **Secrets have no defaults, use a dedicated type, and are never logged.**
3. **`.env` is never committed; `.env.example` is always current and contains no real values.**
4. **No environment-specific value in application code.**
5. **Units belong in the setting's name.**
6. **A key is documented when the capability that needs it is built.**

---

## 11. What this document does not cover

- Secrets management and rotation architecture → [`../architecture/security-architecture.md`](../architecture/security-architecture.md), §5
- Environment separation and deployment → [`../architecture/deployment-architecture.md`](../architecture/deployment-architecture.md)
- Provider role configuration → [`../architecture/ai-gateway.md`](../architecture/ai-gateway.md), §3
- Integration credential handling → [`../architecture/integrations.md`](../architecture/integrations.md), §4
