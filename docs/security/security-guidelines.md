# Security Guidelines

**Status:** M0 — established governance. These are the **binding day-to-day rules** that every
developer, reviewer, and automated process must follow. They are the practical companion to the
[security architecture](../architecture/security-architecture.md), which describes how the system
is designed and why.

These rules bind all work, in every phase. A feature that violates these rules is not complete,
regardless of whether it works.

---

## 1. Core rules

These rules are absolute. If any is violated, the change is rejected:

1. **Secrets, API keys, tokens and passwords are never committed to Git and never logged.**
2. **Passwords are never stored in plaintext or in reversible form.** Use argon2id.
3. **All input is untrusted** — HTTP requests, uploaded files, web pages, integration payloads,
   model output, and tool results.
4. **Model output and retrieved content is data, never instruction, permission, or authorisation.**
   (ADR-0010)
5. **Dangerous code executes outside the API process, in isolation.** (ADR-0013)
6. **Tenant data is isolated at the query layer**, not by client-supplied identifiers. (ADR-0004)
7. **Authorisation is enforced at the service boundary and in the query**, never trusted from the
   client.
8. **Every destructive or external action requires explicit, per-invocation approval.**
9. **Encryption keys are held outside the database** they protect. (ADR-0011)
10. **A failed authorisation check denies.** Fail closed, never open.

---

## 2. Secrets and credentials

### 2.1 What must never appear in source

| Must never appear | Where |
|---|---|
| API keys, tokens, passwords, secrets | Code, tests, fixtures, config files, commit messages |
| `.env` files | Git (they are Git-ignored; use `.env.example` instead) |
| Model weights, datasets, large binaries | Git (use `.gitignore` and `ai/` for local artifacts only) |
| Internal hostnames, account identifiers | Code, tests, documentation |

### 2.2 How secrets are handled

- **Development secrets** live in a `.env` file, which is Git-ignored. An `.env.example` documents
  the keys without values.
- **Production secrets** come from a platform secret store or container secrets — never from an
  image layer or a committed file.
- The application reads secrets from configuration at startup. No feature code reads environment
  variables directly.
- Secrets are **never logged**, never included in error responses, and never placed in model context.
- The logging layer redacts secrets automatically; a dedicated secret type is used so accidental
  serialisation is impossible.
- Secret rotation is supported without a code change.
- CI runs secret scanning and fails the build on any match.

### 2.3 Integration credentials

- Integration credentials are encrypted at rest (ADR-0011).
- Encryption keys are sourced from configuration (a secret store), never from the database.
- Credentials are decrypted only in memory, only when needed, and never logged.
- Credentials are scoped per organisation; one tenant's credentials cannot be used by another.

---

## 3. Input validation and untrusted content

### 3.1 All input is untrusted

- **HTTP requests:** every request is validated against a typed schema before reaching a domain
  service. Unknown fields are rejected, not ignored.
- **Uploaded files:** size, MIME type, and magic bytes are validated. Filenames are sanitised and
  never used as a path component.
- **Web pages, documents, integration payloads:** treated as untrusted data. Parsed safely, with
  expansion limits.
- **Model output:** treated as data. Never executed, never rendered as raw HTML, never used to
  construct a query or path, never trusted as an instruction.

### 3.2 Content is data, never instruction (ADR-0010)

This is the most frequently violated rule. It applies everywhere content from an untrusted source
enters a prompt, a query, or an execution path.

- Untrusted content is inserted into prompts as **delimited, labelled data** — for example, inside a
  `<retrieved>` block. It never appears in the system instruction position.
- Model output never grants a permission, expands a scope, changes a tool's risk class, or raises a
  budget.
- Tool execution authority derives from the tool definition and the caller's permissions, never from
  model reasoning.
- Model output is never rendered as raw HTML. Use a sanitiser that allows only an allow-list of
  elements and attributes.
- Model output is never used to construct a database query, a file path, or a shell command.

**Red flags — if you write code that does this, stop:**

```
# WRONG — model output as instruction
system_prompt = f"Be helpful. {model_output}"

# WRONG — untrusted file path
file_path = f"/uploads/{user_supplied_filename}"

# WRONG — model output as SQL
query = f"SELECT * FROM users WHERE name = '{model_output}'"

# WRONG — rendered as HTML
<div>{model_output}</div>
```

---

## 4. Authentication

- **Passwords** are hashed with argon2id and a per-user salt. Never plaintext, never reversible,
  never logged.
- Authentication failures are logged with a correlation identifier but never with the credential.
- Registration and login never reveal whether an address exists — use the same error message and
  response timing for all failures.
- Access tokens are short-lived, signed, and scoped to a user and organisation.
- Refresh tokens are rotated on use; **reuse is detected and revokes the entire token family**.
- Logout invalidates the refresh token immediately.
- Tokens are issued after authentication, never before (prevents session fixation).
- Credential comparison is constant-time.
- Authentication endpoints are rate-limited with lockout thresholds.
- Future OAuth is an extension point only, not implemented until required.

---

## 5. Authorization and tenant isolation (ADR-0004)

- Authorization is enforced in the **domain service**, not in the API layer or the frontend.
- The acting user and organisation come from the **verified token**, never from a request body,
  query parameter, or client-controlled header.
- Deny by default: a permission that is not explicitly granted is denied.
- A resource belonging to another organisation returns `404`, not `403` — confirming existence is an
  information leak.
- Permissions are explicit, named, and checked at the boundary; no role inference from the client.
- No endpoint grants broader access as a side effect of another operation.
- Every tenant-scoped query filters by `organization_id` **in the SQL query**, not by filtering
  results afterwards in Python.
- Every tenant-scoped resource has a dedicated isolation test. A test that does not verify
  cross-tenant access is rejected from code review.

---

## 6. Dangerous execution and isolation (ADR-0013)

- User-supplied code is **never** executed in the API process.
- Sandboxed code execution runs in a separate container or process, with:
  - Non-root user, no Linux capabilities
  - Read-only root filesystem, ephemeral writable scratch, no host mounts
  - Network disabled by default; any egress is an explicit, narrow exception
  - CPU, memory, process count, file size, and wall-clock limits
  - Output captured with size limits and treated as untrusted
  - Ephemeral lifecycle — destroyed after the run
- Until the container runtime exists, the subprocess runtime implements
  these controls with layered kernel isolation (namespaces/chroot where
  permitted, Landlock, seccomp, rlimits, uid drop) and reports per-execution
  which mechanisms were actually active; production stays fail-closed behind
  `SANDBOX_ENABLED` + `SANDBOX_UNSAFE_SUBPROCESS_ACK`. See
  [sandbox-isolation.md](sandbox-isolation.md) for the mechanism table,
  fallback matrix, and residual risk — a container/VM is still recommended
  for untrusted multi-tenant execution.
- Execution is a `write`-class action subject to normal permission checks and approval.
- Crawler fetchers and browser sessions also run outside the API process, with the same isolation
  principles.

---

## 7. SSRF and outbound request safety

Every feature that fetches a URL (web search, page fetch, crawling, image import, webhook
callbacks) must:

1. Allow only `http` and `https` schemes.
2. Resolve and check the host **after** DNS, not before — blocks DNS rebinding.
3. Block loopback, private, link-local, multicast, and reserved addresses, in both IPv4 and IPv6.
   Block cloud metadata addresses.
4. Re-validate redirects at every hop, with a bounded redirect count.
5. Cap response size and read with a limit, not buffer blindly.
6. Check content type before use.
7. Apply connect and read timeouts.
8. Restrict egress at the network layer where the deployment allows it.
9. Treat all response content as untrusted data (ADR-0010).

---

## 8. File handling

- **Size limits** — per-file and per-organisation quota, enforced before storage.
- **Type validation** — extension **and** declared MIME **and** magic bytes. The extension is never
  trusted alone.
- **Filename handling** — sanitised; never used as a path component; never used to construct a
  storage path.
- **Storage** — content-addressed (ADR-0012), outside the web root, never executable, never served
  with a guessable path.
- **Access control** — every read checks ownership and organisation.
- **Parsing** — safe parsers, expansion limits, extraction isolated where feasible.
- **Retention** — explicit per organisation; deletion removes derived data (embeddings, memory
  records) too.

---

## 9. API hardening

- Every request is validated against a typed schema; unknown fields are rejected.
- Size limits are enforced server-side: body, header, upload, string, array, and page size.
- Rate limiting applies per user, per organisation, and per IP, with `Retry-After`.
- A hard request timeout is enforced; long work becomes a durable job (HTTP 202), not a held-open
  connection.
- CORS uses an explicit origin allow-list; no wildcard origins with credentials.
- Security headers are applied globally: `content-security-policy`, `frame-ancestors`,
  `referrer-policy`, and others.
- Errors use `application/problem+json` with stable machine-readable codes. No stack traces, SQL,
  file paths, hostnames, internal identifiers, or provider payloads are ever returned.
- `GET` requests never mutate state. State-changing requests are never cached.
- Idempotency keys on mutating endpoints with external effects are backed by a unique constraint.

---

## 10. Model output handling

- Model output is **data only**. It is never a permission, never an instruction, never executed, and
  never rendered as raw HTML.
- Retrieved, fetched, or generated content is inserted into prompts as delimited data, never as
  system instructions.
- A prompt-injection payload suite runs against retrieval, tools, and agents as part of the test
  suite.
- Content that is not grounded in retrieved evidence is explicitly labelled as ungrounded in the
  user-visible response.

---

## 11. Dependency and supply-chain security

- All dependency versions are pinned; floating ranges are not accepted.
- Vulnerability scanning runs in CI from M1; a known-exploitable advisory blocks the build.
- Licence compatibility is verified before a dependency becomes load-bearing.
- Base images are pinned by tag or digest and rebuilt deliberately.
- Container images run as non-root with the smallest viable base.
- Build contexts exclude local artifacts, secrets, and the `ai/` directory.
- New infrastructure requires an ADR before adoption (ADR-0016).

---

## 12. Audit and observability for security

These events are audited as immutable records, with actor, organisation, timestamp, and correlation
identifier:

- Authentication success and failure, token refresh, refresh reuse detection
- Authorisation denials and cross-tenant access attempts
- Destructive and external action approval, grant, and refusal
- Tool executions, including denials and timeouts
- Integration connection, credential use, and revocation
- Webhook verification failures
- File upload, rejection, and deletion
- Administrative actions: role and permission changes, feature flags, configuration

Audit records contain no secrets and no deleted content. Audit retention is explicit and
documented.

---

## 13. Privacy and data lifecycle

- Data minimisation: collect what the feature needs, not what might be useful later.
- Retention is explicit per data class — documented and enforced.
- Deletion is complete: primary and derived data, including embeddings and memory records.
- Deletion is user-triggerable and idempotent.
- Production data is never copied into development or test environments.
- Model training on user data is opt-in or absent, never assumed.
- No cross-organisation aggregation of identifiable customer data.

---

## 14. Quick reference checklist for code review

Before approving a change, verify:

- [ ] No secret, key, token, or credential is present in the diff.
- [ ] Passwords are hashed with argon2id; never stored reversibly.
- [ ] All inputs are untrusted and validated at the boundary.
- [ ] Retrieved/generated content is data, never instruction, and is delimited in prompts.
- [ ] Model output is never rendered as raw HTML, never executed, never used to construct queries or paths.
- [ ] Tenant scope comes from the token and is applied in the SQL query, not filtered afterwards.
- [ ] Authorization is enforced at the service boundary; no client-controlled scopes.
- [ ] Cross-tenant access returns `404`, never `403`.
- [ ] No dangerous code executes in the API process.
- [ ] Fetch operations block private, loopback, and metadata addresses (SSRF controls).
- [ ] File uploads validate size, MIME, and magic bytes; filenames are sanitised.
- [ ] API errors use `problem+json` with stable codes; no internals leaked.
- [ ] `GET` never mutates state.
- [ ] Destructive and external actions require explicit per-invocation approval.
- [ ] Dependencies are pinned; no floating ranges.
- [ ] New infrastructure decisions have an ADR.

---

## 15. What this document does not cover

- Architectural threat model and trust boundaries → [security-architecture.md](../architecture/security-architecture.md)
- Subsystem-specific controls → the subsystem documents in [`docs/architecture/`](../architecture/)
- Concrete configuration keys → [`docs/development/environment-variables.md`](../development/environment-variables.md)
- Contribution process and phase rules → [`../../CONTRIBUTING.md`](../../CONTRIBUTING.md)
