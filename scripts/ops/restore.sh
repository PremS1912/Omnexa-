#!/usr/bin/env bash
# Restore a backup.sh dump into TARGET_DATABASE_URL.
# Safety: refuses production-looking targets unless
# CONFIRM_TARGET_OVERWRITE=yes; checksum verified when present
# (missing checksum is an error unless --skip-checksum); any
# pg_restore failure exits non-zero (no swallowed warnings).
set -euo pipefail

BACKUP_FILE="${1:-}"
SKIP_CHECKSUM="${2:-}"
if [[ -z "${BACKUP_FILE}" || ! -f "${BACKUP_FILE}" ]]; then
  echo "ERROR: backup dump file required as first argument." >&2
  echo "Usage: TARGET_DATABASE_URL=... $0 <backup.dump> [--skip-checksum]" >&2
  exit 1
fi
if [[ -z "${TARGET_DATABASE_URL:-}" ]]; then
  echo "ERROR: TARGET_DATABASE_URL is not set." >&2; exit 1
fi
for tool in pg_restore psql; do
  command -v "$tool" >/dev/null 2>&1 || { echo "ERROR: $tool not found in PATH." >&2; exit 1; }
done

# Production guard: host/db/user containing prod/production/live, or a
# Render external hostname, requires explicit confirmation.
TARGET_LC=$(printf '%s' "${TARGET_DATABASE_URL}" | tr '[:upper:]' '[:lower:]')
if [[ "${TARGET_LC}" =~ (prod|production|live|onrender\.com) ]]; then
  if [[ "${CONFIRM_TARGET_OVERWRITE:-}" != "yes" ]]; then
    echo "ERROR: TARGET_DATABASE_URL looks like production." >&2
    echo "Refusing. Set CONFIRM_TARGET_OVERWRITE=yes only if you" >&2
    echo "really mean to overwrite that database." >&2
    exit 1
  fi
  echo "WARNING: production-looking target confirmed via CONFIRM_TARGET_OVERWRITE=yes" >&2
fi

CHECKSUM_FILE="${BACKUP_FILE}.sha256"
if [[ "${SKIP_CHECKSUM}" != "--skip-checksum" ]]; then
  if [[ ! -f "${CHECKSUM_FILE}" ]]; then
    echo "ERROR: checksum file ${CHECKSUM_FILE} missing." >&2
    echo "Pass --skip-checksum only for a dump you trust by other means." >&2
    exit 1
  fi
  echo "==> Verifying SHA256 checksum..."
  # Checksum files store the path as written by backup.sh; verify
  # from the dump's directory so relative names resolve.
  (cd "$(dirname "${BACKUP_FILE}")" && \
    if command -v sha256sum >/dev/null 2>&1; then
      sha256sum -c "$(basename "${CHECKSUM_FILE}")"
    elif command -v shasum >/dev/null 2>&1; then
      shasum -a 256 -c "$(basename "${CHECKSUM_FILE}")"
    else
      echo "ERROR: neither sha256sum nor shasum available." >&2; exit 1
    fi)
fi

PG_CONN_URL=$(printf '%s' "${TARGET_DATABASE_URL}" | sed -E 's#^postgresql\+psycopg://#postgresql://#')
echo "==> Restoring ${BACKUP_FILE} ..."
pg_restore --dbname="${PG_CONN_URL}" --clean --if-exists --no-owner --no-privileges "${BACKUP_FILE}"

echo "==> Verifying restored schema..."
TABLE_COUNT=$(psql "${PG_CONN_URL}" -Atc \
  "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'")
if [[ -z "${TABLE_COUNT}" || "${TABLE_COUNT}" -lt 1 ]]; then
  echo "ERROR: restore produced no public tables." >&2; exit 1
fi
echo "==> Restore verified: ${TABLE_COUNT} public tables."
