# Coding Standards

**Status:** M0 — governance. These standards bind every line of code written from M2 onward.

The goal is not stylistic uniformity for its own sake. Every rule below exists because violating it has
a specific, predictable cost in a codebase that must survive thirty-seven phases.

---

## 1. File and module size

| Rule | Threshold | Why |
|---|---|---|
| One responsibility per file | One component, hook, service, repository, schema or utility per file | A file with two responsibilities is edited for one reason and breaks for another |
| File length | Approaching **~150 lines** means it is doing too much | Long files hide duplication and make review shallow |
| Function length | **~20–40 lines**, single responsibility | A long function has multiple exit conditions and is hard to test honestly |
| Nesting depth | Prefer **3 levels or fewer** | Guard clauses are clearer and less error-prone than nested conditions |

**Rule:** when a file or function grows past its threshold, **split it immediately** — not in a later
cleanup that will not happen.

---

## 2. Naming

Names are the cheapest documentation and the most commonly wasted.

| Kind | Convention | Example |
|---|---|---|
| Function / method | Verb phrase describing the action | `fetch_conversation`, `archive_project` |
| Boolean | Predicate form | `is_loading`, `has_attachments`, `can_publish` |
| Collection | Plural | `messages`, `active_sessions` |
| Class / type | Noun, singular | `ConversationService`, `CrawlRun` |
| Constant | Screaming snake case (Python), screaming snake case (TS) | `MAX_UPLOAD_BYTES` |
| Private member | Leading underscore (Python) or `#` (TS) | `_normalise_key` |
| React component | PascalCase file and symbol | `MessageList.tsx` |
| React hook | `use` prefix | `useConversationStream` |
| Test | Behaviour plus condition | `test_rejects_upload_when_size_exceeds_limit` |

**Prohibited names** — these carry no information and make every later edit a guess:

`data`, `item`, `temp`, `tmp`, `obj`, `result`, `val`, `info`, `stuff`, `thing`, `value1`, `foo`, `bar`,
`handleData`, `doStuff`, `processData`, `utils` (as a file name).

**Rules:**

- Names state **what something is**, not how it is implemented.
- **No abbreviations** except those universally understood in context (`id`, `url`, `api`, `http`).
- **No single-letter names** outside loop indices in trivial scopes.
- A name that needs a comment to explain it is the wrong name.
- Consistent vocabulary: if it is a *conversation* everywhere, it is never a *thread* or a *chat* in code.

---

## 3. Functions

| Rule | Detail |
|---|---|
| Single responsibility | One reason to change |
| Explicit parameters | No ambient state; everything the function needs is passed in |
| Small parameter count | More than four parameters usually means a parameter object |
| No boolean flag parameters | A boolean argument that changes behaviour is two functions |
| Return early | Guard clauses for invalid input rather than deep nesting |
| Predictable return type | A function does not sometimes return a value and sometimes nothing |
| Side effects stated | If a function writes, that is visible in its name and its documentation |

---

## 4. Types

| Rule | Detail |
|---|---|
| Types are explicit | Python annotations everywhere; TypeScript strict mode |
| No escape hatch types | No `Any`, no implicit `any`, no unchecked casts to silence a checker |
| Domain types over primitives | A `ConversationId` is not interchangeable with any other string |
| No `dict`/object passing between layers | Structured types, not stringly-typed payloads |
| Optionality is explicit | A nullable field is typed as nullable, and callers handle it |
| No `# type: ignore` without a reason | A suppression is a recorded decision, never a convenience |

---

## 5. Constants and configuration

- **No magic values.** Every literal that carries meaning becomes a named constant.
- **No environment-specific values in code.** Hostnames, ports, currencies, timeouts and limits come
  from configuration.
- **No secrets in code.** Ever — not even a placeholder that looks real.
- **Units are in the name** where a value could be misread: `timeout_seconds`, `max_upload_bytes`.

---

## 6. Error handling

| Rule | Detail |
|---|---|
| Never swallow an exception silently | A silent `except: pass` is a defect |
| Never catch-and-continue on an unexpected error | Unexpected errors surface |
| Catch specific types | Broad catches hide unrelated failures |
| Errors are typed and meaningful | Domain errors carry context the caller can act on |
| No HTTP concepts in domain code | Status codes belong to the API layer |
| Never leak internals | No stack traces, SQL, paths or provider payloads to a client |
| Fail closed | An authorisation check that errors denies, never allows |
| Log once, at the boundary | A single error is not logged at five levels |

---

## 7. Comments and docstrings

- **Comments explain why, not what.** The code already says what.
- **No commented-out code.** Version control remembers it; the file should not.
- **No misleading comments.** An outdated comment is worse than no comment.
- **Docstrings on public interfaces**: what it does, its parameters, what it returns, what it raises.
- **Every non-obvious decision gets a short rationale**, especially where an alternative looks simpler
  but is wrong.

---

## 8. Python standards

| Concern | Rule |
|---|---|
| Runtime | Pinned version inside the container, not the host install (ADR-0002) |
| Formatting and linting | Ruff, configuration committed, no per-file suppressions without reason |
| Types | `mypy` strict on new code |
| Async | Async where I/O-bound; never block the event loop with synchronous I/O |
| Imports | Explicit; no wildcard imports; standard library first, then third party, then local |
| Data structures | Dataclasses or typed models over loose dictionaries |
| Paths | `pathlib`, never string concatenation |
| Time | Timezone-aware UTC everywhere; never a naive datetime |
| Strings | f-strings; no `%` formatting |
| Dependency management | Declared and pinned; never imported before it is declared |

---

## 9. TypeScript / React standards

| Concern | Rule |
|---|---|
| Mode | `strict` in the compiler configuration |
| Components | Function components with explicit prop types |
| State | Server state through the query layer; local state only for genuine UI state |
| Effects | An effect has a stated reason; no effect that merely mirrors props |
| Derived values | Computed during render, not stored in state |
| API calls | Through the generated contract client, never `fetch` with a hand-written URL |
| Values from the API | Validated at the boundary before use |
| Rendering model output | Rendered as text or sanitised markdown, **never as raw HTML** |
| Keys | Stable, meaningful keys; never an array index for a reorderable list |
| Styling | Shared tokens and utilities, not ad-hoc inline style values |
| Accessibility | Interactive elements are real interactive elements, labelled and keyboard reachable |

**UI rules:** icons rather than emoji for any functional element; no text that overflows its container;
verified at desktop and mobile widths; existing behaviour preserved.

---

## 10. Dependencies

- **Justify every addition** in the change that introduces it.
- **Pin versions.** Floating ranges are not accepted for application dependencies.
- **Prefer the standard library** when it is sufficient.
- **Check maintenance, licence and transitive weight** before adopting.
- **Never import a package that is not declared** in the owning app's manifest.

---

## 11. Structure and layering

These mirror [`../architecture/repository-layout.md`](../architecture/repository-layout.md), §4, and are
repeated here because they are broken most often.

| Layer | May not |
|---|---|
| Domain service | Import an HTTP framework, a vendor SDK, or another domain's models or repository |
| Repository | Contain business rules or call a model provider |
| API route | Contain business logic or query the database directly |
| Frontend | Enforce authorisation, hold secrets, or call a provider directly |

**Rule:** cross-domain interaction goes through the owning domain's service interface. Reading another
domain's table is not a shortcut — it is a coupling that will outlive its welcome.

---

## 12. Comments on generated and vendored code

- Generated code is **never hand-edited**. It is regenerated.
- Generated output is clearly marked as generated, and the generator and its version are recorded.
- Vendored code is not modified in place; if it must change, it is forked deliberately and documented.

---

## 13. The short version

If you remember six rules:

1. **Small files, small functions, one responsibility each.**
2. **Names carry meaning** — no `data`, `item`, `temp`, `obj`, `result`.
3. **Types are explicit; no escape hatches.**
4. **No magic values, no hard-coded configuration, no secrets.**
5. **Never swallow an error; never catch-and-continue.**
6. **Respect the layers** — the boundary rules in §11 are not suggestions.

---

## 14. What this document does not cover

- Where files go → [directory-conventions.md](directory-conventions.md)
- Naming tables and endpoints → [naming-conventions.md](naming-conventions.md)
- Test rules → [testing-standards.md](testing-standards.md)
- Commit rules → [git-conventions.md](git-conventions.md)
- Logging shape → [logging-conventions.md](logging-conventions.md)
