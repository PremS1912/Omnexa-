#!/bin/sh
# Migrations run here only for single-instance deploys (Render free
# tier has no pre-deploy job). Multi-instance / Compose-prod setups
# must set RUN_MIGRATIONS=false on api/worker and run ONE dedicated
# migrate job instead (ADR-0015/0020) — concurrent `alembic upgrade`
# from several containers races.
set -e
if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
  echo "entrypoint: running migrations (RUN_MIGRATIONS=true)"
  alembic upgrade head
else
  echo "entrypoint: skipping migrations (RUN_MIGRATIONS=${RUN_MIGRATIONS})"
fi
exec uvicorn omnexa.main:app --host 0.0.0.0 --port "${PORT:-8000}"
