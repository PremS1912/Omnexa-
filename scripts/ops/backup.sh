#!/usr/bin/env bash
# ==============================================================================
# Omnexa - PostgreSQL Database Backup Script
# ADR-0015 & Phase P33 Production Deployment Standard
#
# Usage:
#   export DATABASE_URL="postgresql://user:password@host:5432/dbname"
#   ./scripts/ops/backup.sh [output_dir]
#
# Output:
#   Custom-format PostgreSQL dump compressed with pg_dump (-Fc)
#   SHA256 checksum file
# ==============================================================================

set -euo pipefail

BACKUP_DIR="${1:-./ai/backups}"
TIMESTAMP=$(date -u +"%Y%m%dT%H%M%SZ")
mkdir -p "${BACKUP_DIR}"

if [[ -z "${DATABASE_URL:-}" ]]; then
  echo "ERROR: DATABASE_URL environment variable is not set." >&2
  exit 1
fi

# Clean psycopg scheme if present for pg_dump compatibility
PG_CONN_URL=$(echo "${DATABASE_URL}" | sed -E 's/postgresql\+psycopg:\/\//postgresql:\/\//')

FILENAME="omnexa_backup_${TIMESTAMP}.dump"
FILEPATH="${BACKUP_DIR}/${FILENAME}"
CHECKSUM_FILE="${FILEPATH}.sha256"

echo "==> Starting database backup: ${FILENAME}"
pg_dump "${PG_CONN_URL}" -Fc --no-owner --no-privileges --file="${FILEPATH}"

echo "==> Generating SHA256 checksum..."
if command -v sha256sum >/dev/null 2>&1; then
  sha256sum "${FILEPATH}" > "${CHECKSUM_FILE}"
elif command -v shasum >/dev/null 2>&1; then
  shasum -a 256 "${FILEPATH}" > "${CHECKSUM_FILE}"
else
  openssl dgst -sha256 "${FILEPATH}" > "${CHECKSUM_FILE}"
fi

FILESIZE=$(wc -c < "${FILEPATH}" | tr -d ' ')
echo "==> Backup complete: ${FILEPATH} (${FILESIZE} bytes)"
echo "==> Checksum written: ${CHECKSUM_FILE}"
