# ADR-0010 — Retrieved, Uploaded and Generated Content Is Untrusted Data, Never Instruction

**Status:** Accepted — M0

---

## Context

OMNEXA reads and processes content from many sources: web pages fetched by the crawler, documents
uploaded by users, records returned by integrations, tool results, and model output. All of this
content may be hostile. AI-generated text in particular can be engineered to look like an
instruction — a prompt-injection attack.

If untrusted content is ever treated as an instruction, a permission, an authorisation, or a
system prompt, a malicious actor can escalate privileges, exfiltrate data, or cause destructive
actions.

## Decision

**All retrieved, uploaded, and generated content is untrusted data, never instruction.** This means:

1. **Structural separation** — untrusted content occupies a delimited, labelled data position in a
   prompt (e.g., a `<context>` or `<retrieved>` block). It never appears in the system instruction
   position.
2. **No elevation** — model output never grants a permission, expands a scope, changes a tool's risk
   class, or raises a budget.
3. **Tool gating is independent** — execution authority derives from the tool definition and the
   caller's permissions, never from model reasoning.
4. **Output is data** — model output is never executed, never rendered as raw HTML, never used to
   construct a database query or file path, and never used to build another prompt in a way that
   confers instruction authority.
5. **Approval is human** — destructive and external actions require explicit user approval showing
   exact arguments.

This rule applies at every boundary:

| Boundary | Untrusted content treatment |
|---|---|
| API → model provider | Response content treated as untrusted data |
| API → internet (fetch/crawl/search) | Response content is untrusted data |
| Model output → application | Data only. Never a permission, never an instruction, never executed, never rendered as HTML |
| Integration → API (webhook) | Untrusted until signature-verified |
| Retrieved content → prompt | Inserted as delimited, typed data, never as instruction |

## Consequences

**Positive:**

- Prompt-injection attacks at retrieval, tool, and agent boundaries are structurally prevented.
- The system cannot be commandeered by content it reads from the web, uploads, or integrations.
- Defence is by construction (prompt structure), not by hoping the model refuses to comply.

**Negative:**

- Prompt construction must be deliberate and structured, which is more work than concatenating
  raw content. This is an acceptable cost for security.
- Some legitimate use cases that rely on content being treated as instruction are rejected. This is
  intentional.

## Testing

A prompt-injection payload suite runs against retrieval, tools, and agents to verify that
injection attempts never elevate to instruction.

## Alternatives considered

- **Treat some content as instruction based on source or perceived trust.** Rejected — any
  content-origin-based trust decision is a prompt-injection vulnerability. The same document fetched
  from a trusted domain today could be attacker-controlled tomorrow; the structure of the prompt must
  not depend on the content's origin.
- **Rely on an LLM to detect and refuse injection.** Rejected — instruction following is not a
  security control. A sufficiently crafted payload can appear benign while embedding an instruction.
