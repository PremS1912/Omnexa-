# Integration Architecture

**Status:** P17 — Salesforce and Certinia PSA read paths and business analytics implemented; framework operational across GitHub, Slack, Salesforce, and Certinia PSA. The API owns connection lifecycle, approvals, audit, and webhook intake; `apps/worker` executes queued integration actions and webhook jobs using PostgreSQL leases.

---

## 1. Purpose

OMNEXA becomes useful to a business when it can read from and act in the systems that business already
uses: GitHub, Slack, Shopify, Salesforce, Certinia PSA and others.

Integrations are also the highest-risk surface in the platform. They hold long-lived credentials, they
reach outside the deployment, and they can change records in systems of record. A mistake here is not
a broken page — it is a modified customer record or a leaked token.

The design therefore does one thing first: **build the framework, not the integrations**.

---

## 2. Framework before integrations

```
IntegrationDefinition   what this integration is, and what it can do
        │
        ▼
Connection              per-organisation credentials, encrypted at rest
        │
        ▼
Action registry         typed inputs, typed outputs, risk class, idempotency
        │
        ▼
Executor                auth refresh · retry · timeout · per-provider rate limiting
        │
        ▼
Webhook receiver        signature verification · replay protection · normalisation
        │
        ▼
Audit log               who · which organisation · which action · args hash · outcome
```

**Rule:** adding an integration is **registration**, not architecture. If adding an integration
requires changing the framework, the framework is wrong and is fixed before the integration is added.

---

## 3. Integration definition

| Field | Purpose |
|---|---|
| `key` | Stable identifier (`github`, `slack`, `salesforce`, `certinia`) |
| `display_name` | Human-facing name |
| `authentication_type` | `oauth2`, `api_key`, `basic`, `custom` |
| `scopes` | The minimum scopes OMNEXA requires, requested explicitly |
| `capabilities` | Declared read and write capabilities, each with a risk class |
| `rate_limits` | Per-integration limits the executor enforces |
| `webhook_support` | Whether the integration can push events, and how they are verified |
| `documentation_url` | Where the authoritative API documentation lives |

**Rule:** requested scopes are the minimum needed for the declared capabilities. An integration that
asks for broad access "for later" is rejected.

---

## 4. Connections and credentials

A **connection** is one organisation's authenticated link to one integration.

| Rule | Detail |
|---|---|
| **Credentials are per organisation** | Never global, never shared between tenants |
| **Credentials are encrypted at rest** | Encryption keys are held outside the database (ADR-0011) |
| **Credentials never appear in logs, errors, audit records or model context** | A serialised credential is never produced for any of those paths |
| **Tokens are refreshed by the framework** | Refresh logic is central, not per integration |
| **Revocation is immediate and complete** | Revoking a connection stops all use and invalidates cached tokens |
| **Expiry is monitored** | A connection that needs reauthorisation is surfaced to the user before it silently fails |
| **A connection is scoped to an organisation and a user context** | Acting as the wrong user is prevented, not merely discouraged |
| **Secret material is held in a dedicated secret type** | Not a plain string in configuration or a model |

The last rule matters because a plain string will eventually be logged, serialised or placed in a
traceback. A dedicated secret type makes the accidental path impossible rather than unlikely.

---

## 5. Actions

Every action an integration exposes is typed and classified.

| Field | Purpose |
|---|---|
| `key` | Stable identifier (`issues.create`, `messages.post`) |
| `input_schema` | Validated before execution |
| `output_schema` | Validated after execution |
| `risk_class` | `read`, `write`, `destructive` or `external` (defined in [agents-and-tools.md](agents-and-tools.md), §3) |
| `idempotent` | Whether repeating the call is safe |
| `requires_approval` | Whether a user must confirm this specific invocation |
| `implementation` | The provider-specific call, isolated behind the framework |

**Rules:**

1. **Read actions are built first.** Write paths are added only after the read path is proven.
2. **Every write action is approval-gated** unless a standing, scoped, revocable grant exists.
3. **Every destructive action is approval-gated, always**, with the exact arguments displayed.
4. **Actions are idempotent where the provider allows it**, using the provider's own idempotency key
   when one exists.
5. **An action's result is normalised** into the tool result envelope so agents and workflows consume
   integrations uniformly.

---

## 6. Webhooks

```
provider → POST /api/v1/webhooks/{integration_key}
              │
              ▼
        1. Raw body retained for signature verification (before parsing)
        2. Signature verified against the configured secret
        3. Timestamp checked against a replay window
        4. Event deduplicated by provider event id
        5. Payload normalised into an internal event shape
        6. Enqueued as a job — never processed inline
        7. Acknowledged
```

**Rules:**

1. **An unverified webhook is rejected**, not processed with a warning.
2. **Signature verification uses the raw body**, so parsing never happens before verification.
3. **Replay protection is mandatory**: timestamp window plus event-id deduplication.
4. **Webhook endpoints are rate limited** and never bypass authentication requirements silently.
5. **Webhook payloads are untrusted data** (ADR-0010). They are normalised and validated before
   anything acts on them.
6. **Processing is asynchronous.** A slow downstream operation never causes the provider to time out
   and retry, doubling the work.

---

## 7. Executor behaviour

| Concern | Rule |
|---|---|
| Authentication | Resolved and refreshed by the framework before the action runs |
| Retries | Transient failures only, bounded, with backoff — never on a non-idempotent write unless the provider supports idempotency keys |
| Timeouts | Every call has a hard timeout; a hung provider call never holds a worker indefinitely |
| Rate limiting | Enforced per integration, respecting provider headers where offered |
| Circuit breaking | A repeatedly failing integration is backed off rather than hammered |
| Payload size | Request and response sizes are bounded |
| Errors | Provider errors are classified into the same closed taxonomy used by the AI Gateway |
| Logging | Provider response bodies are not logged wholesale; a redacted summary is recorded |

---

## 8. Security posture

| Threat | Control |
|---|---|
| Credential leakage | Encryption at rest, dedicated secret type, redaction in logs and errors, never in audit records |
| Cross-tenant credential use | Connections are organisation-scoped; the acting organisation comes from the request context, never from input |
| Scope creep | Minimum scopes requested per declared capability |
| Unauthorised write | Risk class plus per-invocation approval |
| SSRF through integration URLs | Provider base URLs are configuration, resolved server-side; no user-supplied host is ever called |
| Webhook forgery | Signature verification on the raw body plus replay window |
| Webhook flooding | Rate limiting plus deduplication |
| Prompt injection via integration data | Integration responses are untrusted data, never instruction (ADR-0010) |
| Third-party data exfiltration | Only declared actions can send data, and only to the integration that owns the connection |
| Silent token expiry | Expiry monitoring surfaces reauthorisation before failure |

---

## 9. Planned integrations

Order reflects dependency and risk, not importance.

| Integration | Phase | Initial capability |
|---|---|---|
| **GitHub** | 16 | Repository, issue and pull-request read; issue comment write |
| **Slack** | 16 | Channel and message read; message post |
| **Salesforce** | 17 | Object, record and report read; SOQL queries. Writes only after read paths are proven |
| **Certinia PSA** | 17 | Projects, resources, timecards and actuals read; anomaly and status analysis |
| **Shopify** | Later | Product, order and inventory read |
| **Google services** | Later | Depends on Search Console and analytics needs (Phase 19) |

**Rules:** an integration is added when a product capability needs it, never speculatively; the first
two integrations exist to prove the framework; and **Salesforce and Certinia write paths are
explicitly deferred** until read paths are proven and approval gating exists.

---

## 10. Business analysis over integrations

Integrations exist so OMNEXA can answer business questions, not merely fetch records.

Intended capabilities over Salesforce and Certinia (Phase 17):

- Explain a project's status from its actuals and timecards
- Identify anomalies in time or resource data
- Summarise a project or portfolio
- Generate reports from live data
- Answer business questions in natural language, grounded in retrieved records

**Rules:** every such answer carries its source records; a business answer is never produced without
retrieved evidence; and **no analysis automatically writes back** to the system of record.

---

## 11. Testing

| Level | What is verified |
|---|---|
| Framework contract | An integration is added by registration; no framework changes required |
| Credentials | Encrypted at rest; absent from logs, errors, audit records and model context |
| Scope isolation | One organisation's connection is unreachable from another |
| Actions | Schema validation, risk gating, approval enforcement, idempotency behaviour |
| Retries | Only transient failures retried; non-idempotent writes not blindly repeated |
| Webhooks | Signature failure rejected, replay rejected, duplicates ignored, malformed payloads rejected |
| Normalisation | Provider payloads map into a stable internal event shape |
| Sandboxing | All provider calls go through the executor; no direct calls from domain code |

---

## 12. What this document does not cover

- Risk classes and approval mechanics → [agents-and-tools.md](agents-and-tools.md)
- Credential encryption implementation → [security-architecture.md](security-architecture.md)
- Salesforce and Certinia object specifics → Phase 17 implementation
- Search visibility data sources → [seo.md](seo.md), §7
- Workflows built on top of actions → Phase 24
