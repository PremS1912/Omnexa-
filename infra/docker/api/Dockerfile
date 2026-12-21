# Build stage
FROM python:3.12-slim AS builder

WORKDIR /app

# Install build dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies exactly as locked in apps/api/uv.lock
# (the root uv.lock is an empty stub; the real lockfile lives with the
# API project). --frozen fails the build if pyproject and lock drift.
COPY apps/api/pyproject.toml apps/api/uv.lock ./
RUN pip install --no-cache-dir "uv==0.14.0" && \
    uv sync --frozen --no-dev --no-cache

# Production stage
FROM python:3.12-slim AS runner

WORKDIR /app

# Install runtime dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user
RUN addgroup --system --gid 1001 appgroup && \
    adduser --system --uid 1001 --gid 1001 appuser

# Copy the locked virtualenv from builder (same python:3.12-slim base,
# so the interpreter symlink resolves identically).
COPY --from=builder /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH"

# Copy application code
COPY --chown=appuser:appgroup apps/api/src ./src
COPY --chown=appuser:appgroup apps/worker/worker.py ./worker.py
COPY --chown=appuser:appgroup apps/api/alembic.ini .
# Owner lockout recovery (docs/operations/password-reset.md)
COPY --chown=appuser:appgroup scripts/ops/reset_password.py ./scripts/ops/reset_password.py
COPY --chown=appuser:appgroup apps/api/migrations ./migrations
COPY infra/docker/api/entrypoint.sh /app/entrypoint.sh
RUN chmod +x /app/entrypoint.sh

USER appuser

EXPOSE 8000

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONPATH=/app/src

# /healthz is exempt from trusted-host checks, so this works before
# TRUSTED_HOSTS is configured. Worker containers override CMD and do
# not serve HTTP; disable the healthcheck there if your orchestrator
# honours it for workers.
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen(f\"http://127.0.0.1:{os.environ.get('PORT','8000')}/healthz\", timeout=4)" || exit 1

CMD ["/app/entrypoint.sh"]