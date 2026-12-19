#!/usr/bin/env bash
# ==============================================================================
# Omnexa - Post-Deployment Health & Primary Journey Verification Script
# ADR-0020 & Phase P33 Standard
#
# Usage:
#   ./scripts/ops/verify_deployment.sh [BASE_API_URL] [BASE_WEB_URL]
# Example:
#   ./scripts/ops/verify_deployment.sh https://api.staging.omnexa.dev https://staging.omnexa.dev
# ==============================================================================

set -euo pipefail

API_URL="${1:-http://localhost:8000}"
WEB_URL="${2:-http://localhost:3000}"

echo "===================================================================="
echo "OMNEXA POST-DEPLOYMENT VERIFICATION"
echo "Target API: ${API_URL}"
echo "Target Web: ${WEB_URL}"
echo "===================================================================="

# 1. API Liveness Check
echo "--> Checking API Liveness (/healthz)..."
HEALTH_RESP=$(curl -sSf "${API_URL}/healthz" || { echo "ERROR: /healthz check failed" >&2; exit 1; })
echo "    Response: ${HEALTH_RESP}"

# 2. API Readiness Check
echo "--> Checking API Readiness (/readyz)..."
READY_RESP=$(curl -sSf "${API_URL}/readyz" || { echo "ERROR: /readyz check failed" >&2; exit 1; })
echo "    Response: ${READY_RESP}"

# 3. Web Frontend Check
echo "--> Checking Web Frontend Root (/)..."
WEB_STATUS=$(curl -s -o /dev/null -w "%{http_code}" "${WEB_URL}/" || { echo "ERROR: Web check failed" >&2; exit 1; })
if [[ "${WEB_STATUS}" != "200" ]]; then
  echo "ERROR: Web root returned HTTP ${WEB_STATUS} (expected 200)" >&2
  exit 1
fi
echo "    Frontend status: HTTP ${WEB_STATUS} OK"

# 4. OpenAPI schema (skip with SKIP_OPENAPI=1 where docs are disabled
# in production — a 404 there is a configuration choice, not an outage)
if [[ "${SKIP_OPENAPI:-}" == "1" ]]; then
  echo "--> Skipping /openapi.json check (SKIP_OPENAPI=1)"
else
echo "--> Checking API OpenAPI Schema (/openapi.json)..."
SCHEMA_STATUS=$(curl -s -o /dev/null -w "%{http_code}" "${API_URL}/openapi.json" || { echo "ERROR: /openapi.json check failed" >&2; exit 1; })
if [[ "${SCHEMA_STATUS}" != "200" ]]; then
  echo "ERROR: /openapi.json returned HTTP ${SCHEMA_STATUS}" >&2
  exit 1
fi
echo "    OpenAPI schema: HTTP ${SCHEMA_STATUS} OK"
fi

echo "===================================================================="
echo "SUCCESS: All post-deployment health and smoke checks passed."
echo "===================================================================="
