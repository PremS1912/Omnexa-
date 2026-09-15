# ADR-0002 — Python 3.12 in Linux Containers Is the Canonical Runtime

**Status:** Accepted — M0

---

## Context

The owner's development machine runs Python 3.14.7 (with a 3.15.0 release candidate), which is
too new for dependable third-party wheel support in the scientific and AI ecosystems. Application
dependencies must install cleanly and reproducibly across every environment.

Additionally, development happens on Windows 11, but production targets Linux. Running the
application directly on the host Python would couple the application to the development OS and its
specific Python version.

## Decision

The **canonical application runtime is Python 3.12**, running inside a Linux container. The host
Python installation (3.14+) is used for tooling only — linters, formatters, and CLI utilities — never
for running application code.

This applies uniformly:

- The API process runs Python 3.12 in a Linux container.
- All tests execute against the same containerised Python 3.12 environment.
- The Python minor version is pinned in the container image, and CI uses the identical version.

## Consequences

**Positive:**

- Third-party wheels for AI, data, and database libraries are reliably available.
- The application runtime is identical on every developer's machine and in production.
- No "works on my machine" bugs caused by Python version differences.
- Development on Windows and deployment on Linux are decoupled.

**Negative:**

- A container must be running before application code can execute; there is a small setup overhead
  for developers.
- Host Python cannot be used directly for the application, even if it is installed locally.

## Alternatives considered

- **Use the host Python 3.14 directly on Windows.** Rejected — wheel availability and platform
  coupling create ongoing instability.
- **Pin Python 3.13.** Rejected — 3.12 has the most mature wheel coverage for the AI and data
  ecosystem at the time of this decision.
- **Run the application on the host and containers only in production.** Rejected — defeats
  environment parity and introduces the same "works on my machine" class of problems.
