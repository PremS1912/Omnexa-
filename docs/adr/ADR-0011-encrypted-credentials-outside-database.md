# ADR-0011 — Integration Credentials Encrypted at Rest with Keys Held Outside the Database

**Status:** Accepted — M0

---

## Context

OMNEXA integrates with third-party systems (Salesforce, Certinia PSA, GitHub, Slack, etc.). Each
integration requires credentials — API keys, OAuth tokens, client secrets — that grant access to
external systems on behalf of a tenant.

These credentials must be:

1. **Not stored in plaintext** in the database.
2. **Not accessible** if the database is compromised.
3. **Scoped per organisation** so one tenant's credentials cannot be used by another.
4. **Rotatable** without requiring an application redeploy.

## Decision

Integration credentials are **encrypted at rest** in the database, using encryption keys that are
**held outside the database**.

The encryption key is sourced from a platform secret store or container secrets — never from the
database, never from the application code, and never committed to the repository. The application
reads the key from configuration at startup.

Rules:

- Credentials are encrypted before storage and decrypted only in memory when needed.
- The encryption key is never logged, never included in error output, and never placed in model
  context.
- Each organisation's credentials are encrypted with the same key but are scoped per organisation,
  so database-level access still requires application-level tenant isolation to use them.
- Credential rotation is supported without a code change: a new key can be configured, and
  re-encryption can be performed as a migration step.
- Passwords for user authentication use argon2id hashes (never encrypted-and-reversible).

## Consequences

**Positive:**

- A database compromise does not yield plaintext credentials — the attacker still needs the
  external key.
- Credentials are scoped per organisation and never logged.
- Rotation is possible without application changes.
- The pattern is uniform: all sensitive values use the same encryption path.

**Negative:**

- The application depends on an external secret store for key material. This is already a
  requirement for all secrets in production, so there is no additional dependency.
- Key rotation requires re-encryption of stored values, which is a migration step that must be
  managed carefully.

## Alternatives considered

- **Store credentials in plaintext with database-level access control.** Rejected — a database
  compromise directly yields usable credentials.
- **Per-organisation encryption keys.** Rejected — while more secure, it adds significant
  operational complexity (key management, rotation, backup) before there is evidence that a single
  key is insufficient. A single key held outside the database already separates the database
  compromise from plaintext credential access.
- **Client-side encryption.** Rejected — the application must decrypt to use the credentials, so
  the decryption key must be available to the application process.
