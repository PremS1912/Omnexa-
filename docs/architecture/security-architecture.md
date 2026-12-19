# Security Architecture

**Status:** M0 — governance. Controls marked with a phase are implemented with that phase; the rules
bind all work from now on. Binding day-to-day rules are in
[../security/security-guidelines.md](../security/security-guidelines.md).

---

## 1. Governing assumptions

Security in OMNEXA is designed around four assumptions. Every control below follows from them.

1. **Any input may be hostile.** HTTP requests, uploaded files, web pages, integration payloads, model
   output and tool results are all untrusted until proven otherwise.
2. **Any AI-generated instruction may be malicious.** Retrieved or generated content is never treated
   as an instruction, a permission or an authorisation.
3. **Any component may fail.** Fail closed, not open. A failed authorisation check denies.
4. **Any credential will eventually be mishandled by accident.** Design so the accidental path is
   impossible, not merely discouraged.

---

## 2. Trust boundaries

Trust changes at exactly these points. Controls are specified per boundary.

| # | Boundary | Direction | Controls |
|---|---|---|---|
| 1 | Browser → API | inbound | TLS, authentication, input validation, rate limiting, size limits, security headers, CORS allow-list |
| 2 | API → PostgreSQL | internal | Credential from configuration, least-privilege database role, tenant scoping enforced per query |
| 3 | API → model provider | outbound | Credential from configuration, timeouts, no secrets in prompts, response content treated as untrusted |
| 4 | API → internet (fetch, crawl, search) | outbound | SSRF controls (§6), egress restrictions, response content untrusted |
| 5 | Uploaded file → extraction | inbound | Size limits, magic-byte validation, filename sanitisation, safe parsers, expansion limits |
| 6 | Integration → webhook endpoint | inbound | Signature verification on raw body, replay window, deduplication, rate limiting |
| 7 | Model output → application | internal | **Data only.** Never a permission, never an instruction, never executed, never rendered as HTML |
| 8 | User code → sandbox | inbound | Full isolation: no network, no host filesystem, resource limits, non-root, read-only root |
| 9 | Application → external system | outbound | Declared actions only, risk class, per-invocation approval, credential isolation per organisation |

---

## 3. Authentication

| Control | Rule |
|---|---|
| Password storage | argon2id with per-user salt. Never plaintext, never reversible, never logged |
| Password policy | Minimum length enforced; breached-password checks where available; no composition theatre |
| Access tokens | Short-lived, signed, scoped to a user and organisation |
| Refresh tokens | Rotated on use via `POST /api/v1/auth/refresh`; **reuse is detected and revokes the family**; expired tokens rejected |
| Token storage (web) | Refresh token in an **httpOnly cookie** scoped to `/api/v1/auth` (Secure in production, SameSite=Lax); access token in memory only. The API still returns the pair in the body for existing clients — removing that is a frontend-coordinated breaking change; clients must not persist the refresh token in local/session storage once on the cookie |
| Login lockout | DB-backed (`login_lockouts`, migration 0024), keyed by hashed (email, IP), shared across replicas |
| Logout | Invalidates the refresh token immediately |
| Session fixation | Tokens are issued after authentication, never before |
| Timing attacks | Credential comparison is constant-time; failed logins return one generic error regardless of cause |
| Enumeration | Registration and login never reveal whether an address exists |
| Brute force | Rate limiting and lockout thresholds on authentication endpoints |
| Future OAuth | Extension points defined; not implemented until required (Phase 35) |

**Rules:** authentication failures are logged with a correlation identifier but never with the
credential; and no authentication state exists in client-controlled storage that the server trusts.

---

## 4. Authorization and multi-tenancy

| Rule | Detail |
|---|---|
| Enforcement point | **The domain service**, with tenant scoping applied in the query (ADR-0004) |
| Deny by default | A permission that is not explicitly granted is denied |
| Acting context | User and organisation come from the verified token, never from a request body, query parameter or header the client controls |
| Tenancy | Every tenant-scoped query filters by `organization_id` in the database query, not in application code afterwards |
| Cross-tenant response | `404`, not `403`, so existence is not confirmed |
| Permissions | Explicit, named, checked at the boundary; no role inference from the client |
| Elevation | No endpoint grants broader access as a side effect of another operation |
| Testing | Every tenant-scoped resource has a dedicated isolation test |

---

## 5. Secrets management

| Rule | Detail |
|---|---|
| Never committed | No secret, key, token or password enters Git, for any reason, including temporarily |
| Never logged | Secrets are redacted by the logging layer; a dedicated secret type is used so accidental serialisation is impossible |
| Never in responses | Errors and API responses contain no credentials, endpoints or internal identifiers |
| Never in prompts | Secrets are never placed in model context |
| Development | `.env` file, Git-ignored, with `.env.example` documenting the keys |
| Production | Platform secret store or container secrets; never an image layer |
| Rotation | Supported without a code change; a rotation does not require a deploy of new logic |
| Scanning | CI runs secret scanning and fails on a match |

---

## 6. SSRF and outbound request safety

Any feature that fetches a URL is a potential SSRF vector — web search, page fetch, crawling, image
import, webhook callbacks.

**Required controls for every outbound fetch:**

1. **Scheme allow-list** — `http` and `https` only.
2. **Host resolution checked after DNS**, not before. Blocks DNS rebinding.
3. **Blocked ranges:** loopback, private, link-local, multicast, reserved and cloud metadata
   addresses, in both IPv4 and IPv6.
4. **Redirects re-validated** at every hop, with a bounded redirect count.
5. **Response size capped** and read with a limit, not buffered blindly.
6. **Content type checked** before use.
7. **Timeouts** on connect and read.
8. **Egress restricted** at the network layer where the deployment allows it.
9. **Response content is untrusted data** (ADR-0010).

---

## 7. Prompt injection defence

The platform reads web pages, documents, integration records and tool output. All of it may contain
text engineered to look like an instruction.

| Control | Rule |
|---|---|
| Structural separation | Untrusted content occupies a delimited, labelled data position — never a system or instruction position |
| No elevation | Model output never grants a permission, expands a scope, changes a tool's risk class or raises a budget |
| Tool gating is independent | Tool execution authority derives from the tool definition and the caller's permissions, never from model reasoning |
| Approval is human | Destructive and external actions require explicit user approval showing exact arguments |
| Output is data | Model output is never executed, never rendered as raw HTML, never used to construct a query or path |
| Testing | A prompt-injection payload suite runs against retrieval, tools and agents |

---

## 8. Code execution isolation

User-supplied code is never executed in the API process (ADR-0013).

| Control | Rule |
|---|---|
| Runtime | Separate container or process, never the API worker |
| Privileges | Non-root, no capabilities, dropped by default |
| Filesystem | Read-only root, ephemeral writable scratch, no host mounts |
| Network | Disabled by default; any egress is an explicit, narrow exception |
| Resources | CPU, memory, process count, file size and wall-clock limits |
| Output | Captured with size limits; treated as untrusted |
| Lifecycle | Ephemeral and destroyed after the run |
| Approval | Execution is a `write`-class action with normal permission checks |

---

## 9. Browser and computer-use isolation

Phase 15 capabilities are the highest-risk surface in the platform.

- **Isolated runtime**, separate from the API process, with its own profile per organisation.
- **Credentials are never exposed to the model.** A login is performed by the runtime; the model sees
  only the result.
- **Every navigation and interaction is logged.**
- **Downloads are bounded** and treated as untrusted files.
- **High-impact actions require approval** — submitting a form, making a purchase, sending a message.
- **Sessions are destroyed** after use; no persistent shared browser profile.

---

## 10. File handling

| Control | Detail |
|---|---|
| Size limits | Per-file and per-organisation quota, enforced before storage |
| Type validation | Extension **and** declared MIME **and magic bytes**. The extension is never trusted alone |
| Filename handling | Sanitised; never used as a path component; never used to construct a storage path |
| Storage | Content-addressed, outside the web root, never executable, never served with a guessable path |
| Access control | Every read checks ownership and organisation |
| Parsing | Safe parsers, expansion limits, extraction isolated where feasible |
| Virus scanning | Considered and added where the deployment supports it |
| Retention | Explicit per organisation; deletion removes derived data too |

---

## 11. API hardening

| Control | Rule |
|---|---|
| Input validation | Every request validated against a typed schema; unknown fields rejected |
| Size limits | Body, header, upload, string, array and page-size limits all enforced server-side |
| Rate limiting | Per user, per organisation and per IP, with `Retry-After` |
| Timeouts | Hard request ceiling; long work becomes a job |
| CORS | Explicit origin allow-list; no wildcard with credentials |
| Security headers | Applied globally, including content-security-policy, frame-ancestors and referrer-policy |
| Error hygiene | Problem+json with stable codes; no stack traces, SQL, paths or internal identifiers |
| Idempotency | Keys on mutating endpoints with external effects, backed by a unique constraint |
| Method discipline | `GET` never mutates; state-changing requests are never cached |

---

## 12. Encryption

| Data | Protection |
|---|---|
| In transit | TLS everywhere, including between internal services where the deployment supports it |
| Integration credentials | Encrypted at rest, keys held outside the database (ADR-0011) |
| Passwords | argon2id hashes, never encrypted-and-reversible |
| Backups | Encrypted at rest |
| Secrets | Secret store with access control and audit |
| Logs | No sensitive content by design; log stores are access-controlled |

**Rule:** encryption keys are held outside the database they protect, so a database compromise does not
yield plaintext credentials.

---

## 13. Audit and observability for security

Audited events (immutable, with actor, organisation, timestamp and correlation identifier):

- Authentication success and failure, token refresh, refresh reuse detection
- Authorisation denials and cross-tenant access attempts
- Destructive and external action approval, grant and refusal
- Tool executions, including denials and timeouts
- Integration connection, credential use and revocation
- Webhook verification failures
- File upload, rejection and deletion
- Administrative actions: role and permission changes, feature flags, configuration

**Rules:** audit records contain no secrets and no deleted content; audit records are not user-editable;
and audit retention is explicit.

---

## 14. Dependency and supply-chain security

- **Versions are pinned**; floating ranges are not accepted for application dependencies.
- **Vulnerability scanning runs in CI** from M1; a known-exploitable advisory blocks the build.
- **Licence compatibility is verified** before a dependency becomes load-bearing.
- **Base images are pinned** by tag or digest and rebuilt deliberately.
- **Container images run as non-root** with the smallest viable base.
- **Build contexts exclude** local artifacts, secrets and the `ai/` directory.

---

## 15. Privacy and data lifecycle

- **Data minimisation**: collect what the feature needs, not what might be useful later.
- **Retention is explicit per data class**, documented and enforced.
- **Deletion is complete**: primary and derived data, including embeddings and memory records.
- **Deletion is user-triggerable** and idempotent.
- **Production data is never copied** into development or test environments.
- **Model training on user data is opt-in or absent**, never assumed.
- **No cross-organisation aggregation** of identifiable customer data.

---

## 16. Security as a phase gate

Security is not a phase that finishes. Every phase must:

1. Identify the new trust boundaries the phase introduces.
2. Add controls at each.
3. Add tests covering the phase's security surface, including adversarial cases.
4. Update this document and the security guidelines if the posture changed.
5. Report security considerations in its completion report.

**A phase with unaddressed security findings is not complete**, regardless of whether its features work.

---

## 17. What this document does not cover

- Day-to-day binding rules → [../security/security-guidelines.md](../security/security-guidelines.md)
- Concrete configuration keys → [../development/environment-variables.md](../development/environment-variables.md)
- Tool risk classes in detail → [agents-and-tools.md](agents-and-tools.md)
- Integration credential mechanics → [integrations.md](integrations.md)
- Database-level controls → [database-strategy.md](database-strategy.md)
- Deployment hardening → [deployment-architecture.md](deployment-architecture.md)
