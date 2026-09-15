# Naming Conventions

**Status:** M0 — governance. These conventions bind every identifier written from M2 onward.

A name is read far more often than it is written. The cost of a bad name is paid on every subsequent
read; the cost of a good name is paid once.

---

## 1. Case by artefact

| Artefact | Case | Example |
|---|---|---|
| Python module, package | `snake_case` | `conversations/`, `ai_gateway.py` |
| Python class, type | `PascalCase` | `ConversationService` |
| Python function, method, variable | `snake_case` | `fetch_conversation` |
| Python constant | `SCREAMING_SNAKE_CASE` | `MAX_UPLOAD_BYTES` |
| TypeScript file (component) | `PascalCase` | `MessageList.tsx` |
| TypeScript file (non-component) | `kebab-case` | `api-client.ts` |
| TypeScript component, type, interface | `PascalCase` | `MessageList`, `ConversationSummary` |
| TypeScript variable, function | `camelCase` | `fetchConversations` |
| TypeScript constant | `SCREAMING_SNAKE_CASE` | `MAX_UPLOAD_BYTES` |
| Directory (non-Python) | `kebab-case` | `api-keys/`, `ai-gateway/` |
| URL path segment | `kebab-case` | `/api-keys`, `/crawl-runs` |
| Database table | `snake_case`, plural | `conversations`, `crawl_pages` |
| Database column | `snake_case` | `organization_id` |
| JSON field | `snake_case` | `created_at`, `next_cursor` |
| Environment variable | `SCREAMING_SNAKE_CASE` | `DATABASE_URL` |
| Migration file | ordinal + verb + subject | `0012_add_message_usage_columns` |
| ADR file | number + kebab slug | `ADR-0003-uuidv7-primary-keys.md` |
| Test file (Python) | `test_<subject>.py` | `test_conversation_service.py` |
| Test file (TS) | `<Subject>.test.tsx` | `MessageList.test.tsx` |
| Branch | `type/scope` | `feat/gateway-error-mapping` |

---

## 2. Choosing a name

| Rule | Detail |
|---|---|
| State what it is, not how | `active_conversations`, not `filtered_list` |
| Verb for functions | `archive_conversation`, not `conversation_archive` |
| Predicate for booleans | `is_archived`, `has_attachments`, `can_publish` |
| Plural for collections | `messages`, not `message_list` |
| Singular for a value | `message`, not `messages` when it is one |
| Units in the name | `timeout_seconds`, `max_upload_bytes`, `retention_days` |
| Domain vocabulary | The same concept has the same name everywhere |
| No abbreviations | Except `id`, `url`, `api`, `http`, `json`, `pdf` |
| No negation-heavy names | `is_disabled` beats `is_not_enabled` |
| No redundant context | `ConversationMessage`, not `ConversationMessageObject` |
| No type suffixes | `messages`, not `messages_array` |

---

## 3. Prohibited names

These appear in every codebase that becomes unmaintainable. They are prohibited outright.

| Prohibited | Why |
|---|---|
| `data`, `info`, `stuff`, `thing` | Describe nothing |
| `item`, `obj`, `object` | The type already says that |
| `temp`, `tmp` | Suggests the code is unfinished |
| `result`, `output`, `response` as a local variable | Says nothing about the content |
| `val`, `value`, `variable` | Says nothing |
| `handleData`, `processData`, `doStuff`, `runIt` | Names the mechanism, never the purpose |
| `utils.py`, `helpers.ts`, `common.ts` | A file with no defined responsibility attracts everything |
| `manager`, `handler`, `processor` without a domain | What does it manage? Handle what? |
| `foo`, `bar`, `baz` outside a documentation example | Meaningless |
| Single letters | Except loop indices in a trivial scope |
| `x2`, `newVersion`, `v2` | Says nothing about what is different |

**Rule:** `utils` is not a module. If a function has no home, it belongs to a domain — or it is not
needed.

---

## 4. Domain vocabulary

One concept, one name. These are fixed.

| Concept | The name | Never |
|---|---|---|
| A conversation thread | `conversation` | thread, chat, session |
| One message in a thread | `message` | entry, turn, prompt |
| An organisation (tenant) | `organization` | tenant, account, company, workspace |
| A person using the platform | `user` | account, member, person |
| Authentication identity | `credential` | login, auth record |
| A stored document | `document` | file (a file is the upload; the document is the ingested content) |
| The unit of retrieval | `chunk` | segment, fragment, part |
| A model capability label | `role` | tier, class, mode |
| A provider | `provider` | vendor, backend, engine |
| An installed provider integration | `adapter` | driver, client, connector |
| A tool the model may invoke | `tool` | function, action, capability |
| A capability in an external system | `action` | operation, call, command |
| An external system connection | `integration` / `connection` | plugin, app, addon |
| A background unit of work | `job` | task, worker, async item |
| A ranked recommendation | `opportunity` | suggestion, insight, item |
| One measurement from a source | `finding` / `signal` | metric, datapoint, record |
| A tenant-scoped boundary | `organization_id` | org, tenant_id, account_id |

**Rule:** if the code and this table disagree, the code is wrong.

---

## 5. Database naming

| Artefact | Rule | Example |
|---|---|---|
| Table | Plural, `snake_case`, domain-owned | `conversations`, `agent_runs` |
| Primary key | `id` | `id` |
| Foreign key | `<singular_referenced_table>_id` | `conversation_id`, `organization_id` |
| Timestamp | `<verb>_at` | `created_at`, `deleted_at`, `expires_at` |
| Boolean | `is_` / `has_` / `can_` prefix | `is_archived`, `has_embedding` |
| Count | `<noun>_count` | `message_count` |
| Enum-ish column | Noun describing the value | `status`, `risk_class` |
| Join table | Both table names, alphabetical | `project_members` |
| Index | `ix_<table>_<columns>` | `ix_messages_conversation_id` |
| Unique constraint | `uq_<table>_<columns>` | `uq_users_email` |

**Rules:** no abbreviations (`organization_id`, never `org_id`); no `tbl_` prefixes; no reserved words;
name the relationship, not the type.

---

## 6. API naming

| Artefact | Rule | Example |
|---|---|---|
| Collection path | Plural noun, `kebab-case` | `/api/v1/conversations` |
| Item path | Identifier is opaque | `/api/v1/conversations/{conversation_id}` |
| Action sub-resource | Verb as a noun-free sub-path | `POST /api/v1/conversations/{id}/archive` |
| Query parameter | `snake_case` | `?limit=50&next_cursor=…` |
| Request/response field | `snake_case` | `created_at` |
| Error code | `domain.snake_case_reason` | `gateway.provider_timeout` |
| Header | Standard `Kebab-Case` | `X-Request-ID`, `Idempotency-Key` |
| Enum value | Lowercase `snake_case` string | `"in_progress"` |

**Rules:** no verbs in collection paths; no camelCase in JSON; enum values are stable strings, never
numbers; identifiers are never sequential integers.

---

## 7. Configuration naming

| Rule | Detail |
|---|---|
| Environment variables | `SCREAMING_SNAKE_CASE`, prefixed by area where helpful |
| Grouping | Related settings share a prefix: `DATABASE_` |
| Secrets marked | A name ending `_SECRET`, `_KEY`, `_TOKEN` or `_PASSWORD` signals secret handling |
| Units in the name | `_SECONDS`, `_BYTES`, `_LIMIT`, `_DAYS` |
| Boolean settings | Positive form: `ENABLE_X`, never `DISABLE_X` |
| No environment in the name | `LOG_LEVEL`, not `DEV_LOG_LEVEL` |
| Application settings | Field names in the settings object mirror the variable in lowercase |

---

## 8. Test naming

Test names state **the behaviour and the condition that triggers it**.

```
test_<behaviour>_when_<condition>
test_rejects_upload_when_size_exceeds_limit
test_returns_404_when_conversation_belongs_to_another_organisation
test_ends_run_with_budget_exhausted_when_step_limit_is_reached
```

Never `test_1`, `test_works`, `test_conversation`, `test_fix`.

---

## 9. Git naming

| Artefact | Rule |
|---|---|
| Branch | `type/scope-in-kebab-case` |
| Commit subject | `type(scope): imperative lowercase description` |
| Commit scope | The domain or area: `gateway`, `identity`, `seo`, `infra`, `docs` |
| Tag | Decided at first release (Phase 33) |

---

## 10. The short version

1. **Describe the content, not the type or the mechanism.**
2. **Verbs for actions, predicates for booleans, plurals for collections.**
3. **Units in the name whenever a unit exists.**
4. **One concept, one name — no synonyms, no abbreviations.**
5. **No `utils` module, ever.**
6. **If a name needs a comment, the name is wrong.**

---

## 11. What this document does not cover

- Where files live → [directory-conventions.md](directory-conventions.md)
- Broader code style → [coding-standards.md](coding-standards.md)
- API shape and versioning → [`../architecture/api-strategy.md`](../architecture/api-strategy.md)
- Database structure and migrations → [database-conventions.md](database-conventions.md)
