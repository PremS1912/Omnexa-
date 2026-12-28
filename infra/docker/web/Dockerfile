# Build stage. Node 22 LTS (20.12 was EOL); dependencies install with
# npm ci from the committed package-lock.json, never floating.
FROM node:22-alpine AS builder

WORKDIR /app

# Install dependencies
COPY package.json package-lock.json ./
COPY packages/config/package.json packages/config/
COPY packages/contracts/package.json packages/contracts/
COPY apps/web/package.json apps/web/
RUN npm ci --workspaces --include-workspace-root

# Copy source
COPY . .

# NEXT_PUBLIC_* values are inlined at build time. Hosts such as Render
# pass service env vars as Docker build args, so declare it here.
# Empty default = same-origin browser calls + server-side rewrite
# (API_PROXY_URL/API_PROXY_HOSTPORT below). Set only for legacy
# direct browser->API mode.
ARG NEXT_PUBLIC_API_URL=
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL

# Next.js rewrites() destinations are baked into the routes manifest
# at BUILD time (standalone server does not re-evaluate next.config.js
# rewrites from runtime env), so the server-side API proxy target must
# be present during `next build`. Render passes service env vars as
# Docker build args only for ARGs declared here; without these the
# rewrite silently fell back to http://localhost:8000 in production
# and every /api/* call 500'd. API_PROXY_URL (full override) wins over
# API_PROXY_HOSTPORT (Render fromService internal hostport).
ARG API_PROXY_URL=
ARG API_PROXY_HOSTPORT=
ENV API_PROXY_URL=$API_PROXY_URL
ENV API_PROXY_HOSTPORT=$API_PROXY_HOSTPORT

# Build the application
RUN npm run build --workspace=@omnexa/web

# Production stage
FROM node:22-alpine AS runner

WORKDIR /app

ENV NODE_ENV=production

# Create non-root user
RUN addgroup --system --gid 1001 nodejs && \
    adduser --system --uid 1001 nextjs

# Copy built application
COPY --from=builder --chown=nextjs:nodejs /app/apps/web/.next/standalone ./
COPY --from=builder --chown=nextjs:nodejs /app/apps/web/.next/static ./apps/web/.next/static
# PWA manifest, service worker, offline page, icons (H16: without this
# they 404 in the deployed image).
COPY --from=builder --chown=nextjs:nodejs /app/apps/web/public ./apps/web/public

USER nextjs

EXPOSE 3000

ENV PORT=3000
ENV HOSTNAME="0.0.0.0"

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD wget -q -O /dev/null "http://127.0.0.1:${PORT:-3000}/" || exit 1

CMD ["node", "apps/web/server.js"]
