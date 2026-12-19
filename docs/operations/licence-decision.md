# Licence decision — OWNER DECISION REQUIRED (not chosen here)

Current contradictory state (2026-12-19):
- No `LICENSE` file in the repo root.
- README "License": not yet chosen, treat as all-rights-reserved.
- `apps/api/pyproject.toml`: `license = {text = "Proprietary"}`.
- The GitHub repository has been public, so the code is readable
  regardless; without a licence, default copyright applies (others
  may view/fork on GitHub per its terms but get no reuse rights).

This document does not choose. Options for the owner:

| Option | Effect | Then update |
|---|---|---|
| Proprietary / all rights reserved | No reuse rights; consider making the repo private | Add `LICENSE` (proprietary notice), README, pyproject (already matches) |
| MIT | Anyone may use/copy/modify/sell with notice | Add MIT `LICENSE`, README, pyproject `license = {text = "MIT"}` |
| Apache-2.0 | Like MIT + patent grant + NOTICE handling | Add Apache `LICENSE` (+NOTICE if used), README, pyproject |
| Source-available (e.g. BUSL/Elastic) | Readable, restricted commercial use | Add licence text, README, pyproject; check dependency compatibility |

Also decide: copyright holder name/year for the notice, and whether
the repo stays public. Until decided, contributors should assume
all-rights-reserved and not add third-party code with incompatible
terms. Third-party dependencies keep their own licences either way
(OmniRoute image is upstream MIT; check `package-lock.json` /
`apps/api/uv.lock` for the full set before any commercial release).
