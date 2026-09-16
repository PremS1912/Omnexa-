# PR template — based on CONTRIBUTING.md §5 and workflow.md §5
# https://docs.github.com/en/communities/using-templates-to-encourage-
#   useful-issues-and-pull-requests/creating-a-pull-request-template-
#   for-your-repository

## Scope

- [ ] I confirmed the milestone (M1) is approved
- [ ] This change does ONE thing — no unrelated refactoring

**What changed (in behaviour, not files):**
<!-- Describe the behavioural change, not the file list -->

**Why:**
<!-- Explain the reasoning. A diff alone is not enough. -->

## Review checklist

- [ ] Boundary: respects domain boundaries and layer responsibilities
- [ ] Tenancy: tenant-scoped access is filtered in the query, not after it
- [ ] Security: trust boundaries touched and controls added
- [ ] Secrets: no secret, credential or environment value in the diff
- [ ] Errors: failures are typed, mapped and free of internal detail
- [ ] Observability: new work emits a structured log record where appropriate
- [ ] Cost: no paid provider call in a loop or without bounds
- [ ] Imports: every import resolves to a real module with the exact exported name
- [ ] Documentation: updated in the same change (ADR-0018 if a decision was made)
- [ ] Deletions: every deletion is justified

## Verification

- [ ] Lint: `ruff check .`
- [ ] Format: `ruff format --check .`
- [ ] Types: `mypy --strict .`
- [ ] Tests: `pytest` passes (including new tests)
- [ ] Migration: applies from zero on a fresh database (if applicable)
- [ ] CI: green on this branch

## Approval

- [ ] I request approval for the next milestone after this phase is verified.
