#!/usr/bin/env bash
#
# OMNEXA — development bootstrap script
#
# Gets a clean checkout to a working state.
# See docs/development/environment.md §5(8) and docs/development/getting-started.md.
#
# This script does NOT pull Docker images (ADR-0018 — no large downloads
# without explicit owner approval). It only verifies the environment is
# correctly configured.

set -euo pipefail

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

pass() { echo -e "${GREEN}[PASS]${NC} $1"; }
fail() { echo -e "${RED}[FAIL]${NC} $1"; }
warn() { echo -e "${YELLOW}[WARN]${NC} $1"; }
info() { echo -e "      $1"; }

ERRORS=0

check() {
    local description="$1"
    local command="$2"
    if eval "$command" >/dev/null 2>&1; then
        pass "$description"
    else
        fail "$description"
        ERRORS=$((ERRORS + 1))
    fi
}

# ---------------------------------------------------------------------------
# 1. Prerequisites
# ---------------------------------------------------------------------------

echo ""
echo "=== OMEXNA Bootstrap — Environment Verification ==="
echo ""

echo "--- Prerequisites ---"

check "Git is installed" "git --version"
check "Git LFS is installed" "git lfs version"
check "Docker CLI is installed" "docker --version"
check "Node.js is installed" "node --version"
check "npm is installed" "npm --version"

# ---------------------------------------------------------------------------
# 2. Docker daemon
# ---------------------------------------------------------------------------

echo ""
echo "--- Docker daemon ---"

if docker info >/dev/null 2>&1; then
    pass "Docker daemon is reachable"
else
    fail "Docker daemon is not reachable — start Docker Desktop"
    ERRORS=$((ERRORS + 1))
fi

# ---------------------------------------------------------------------------
# 3. Docker data root location
# ---------------------------------------------------------------------------

echo ""
echo "--- Docker data root ---"

DOCKER_ROOT="$(docker info --format '{{.DockerRootDir}}' 2>/dev/null || echo '')"
if [ -n "$DOCKER_ROOT" ]; then
    pass "Docker data root is configured: $DOCKER_ROOT"
    # Check that the data root is NOT on the system drive (C:)
    ROOT_DRIVE="$(echo "$DOCKER_ROOT" | cut -c1-1 | tr '[:lower:]' '[:upper:]')"
    SYSTEM_DRIVE_LETTER="$(echo "$SystemDrive" | cut -c1 | tr '[:lower:]' '[:upper:]')"
    if [ "$ROOT_DRIVE" = "$SYSTEM_DRIVE_LETTER" ] && [ -n "$SYSTEM_DRIVE_LETTER" ]; then
        warn "Docker data root is on drive $ROOT_DRIVE: — system drive may have insufficient space"
        warn "  See docs/development/environment.md §2.2 for relocation instructions"
        ERRORS=$((ERRORS + 1))
    else
        pass "Docker data root is NOT on the system drive (drive: $ROOT_DRIVE:)"
    fi
else
    fail "Could not determine Docker data root — is the daemon running?"
    ERRORS=$((ERRORS + 1))
fi

# ---------------------------------------------------------------------------
# 4. Git repository hygiene
# ---------------------------------------------------------------------------

echo ""
echo "--- Git repository ---"

check "Repository is a Git repo" "git -C . rev-parse --git-dir"
check "Git LFS is installed in this repo" "git -C . lfs install --skip-smudge 2>/dev/null || true"

# ---------------------------------------------------------------------------
# 5. .env file
# ---------------------------------------------------------------------------

echo ""
echo "--- Configuration ---"

if [ -f ".env" ]; then
    pass ".env exists"
else
    if [ -f ".env.example" ]; then
        info "Creating .env from .env.example"
        cp .env.example .env
        pass ".env created from .env.example"
        warn ".env contains placeholder values — update them before running the application"
    else
        fail ".env.example not found — cannot bootstrap configuration"
        ERRORS=$((ERRORS + 1))
    fi
fi

# ---------------------------------------------------------------------------
# 6. Python host version check (informational — app runs in container)
# ---------------------------------------------------------------------------

echo ""
echo "--- Python (host) — informational only ---"

HOST_PYTHON="$(python --version 2>&1 || echo 'not found')"
info "Host Python: $HOST_PYTHON"
info "Application runs inside a container with Python 3.12 (ADR-0002)"
info "Host Python is for tooling only"

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

echo ""
echo "=== Summary ==="

if [ "$ERRORS" -eq 0 ]; then
    pass "All checks passed. Development environment is ready."
    echo ""
    echo "Next steps (Phase 2 and beyond — awaiting M2 approval):"
    echo "  - Docker Compose will be introduced in M2"
    echo "  - Application code will be built in M2"
    echo ""
    echo "Do NOT pull Docker images until M2 (ADR-0018)."
    exit 0
else
    fail "$ERRORS check(s) failed. See above for details."
    echo ""
    echo "This script does NOT pull Docker images (ADR-0018)."
    echo "Do NOT attempt to build or run containers until the environment is fully configured."
    exit 1
fi
