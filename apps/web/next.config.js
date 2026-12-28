/** @type {import('next').NextConfig} */

// The browser may call the API cross-origin when NEXT_PUBLIC_API_URL is
// an absolute URL; allow exactly that origin in connect-src.
function apiOrigin() {
  const raw = process.env.NEXT_PUBLIC_API_URL;
  if (!raw) return '';
  try {
    return ` ${new URL(raw).origin}`;
  } catch {
    return '';
  }
}

// Next.js injects inline bootstrap scripts, so script-src needs
// 'unsafe-inline' until a nonce middleware is adopted; everything
// else is locked to same-origin. No eval, no objects, no framing.
const contentSecurityPolicy = [
  "default-src 'self'",
  "script-src 'self' 'unsafe-inline'",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  `connect-src 'self'${apiOrigin()}`,
  "worker-src 'self'",
  "manifest-src 'self'",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join('; ');

const nextConfig = {
  output: 'standalone',
  reactStrictMode: true,
  poweredByHeader: false,
  env: {
    // Changes every build; the service worker uses it as its cache
    // version so deploys never serve a stale shell from an old cache.
    NEXT_PUBLIC_BUILD_ID: process.env.NEXT_PUBLIC_BUILD_ID || Date.now().toString(36),
  },
  experimental: {
    optimizePackageImports: ['@omnexa/contracts'],
  },
  async headers() {
    return [
      {
        source: '/:path*',
        headers: [
          { key: 'Content-Security-Policy', value: contentSecurityPolicy },
          // Browsers ignore HSTS over plain http (local dev).
          {
            key: 'Strict-Transport-Security',
            value: 'max-age=63072000; includeSubDomains',
          },
          {
            key: 'Permissions-Policy',
            value:
              'camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()',
          },
          { key: 'Cross-Origin-Opener-Policy', value: 'same-origin' },
          { key: 'X-Content-Type-Options', value: 'nosniff' },
          { key: 'X-Frame-Options', value: 'DENY' },
          { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
        ],
      },
      {
        // Service worker must never be served stale, or updates stall.
        source: '/sw.js',
        headers: [
          { key: 'Content-Type', value: 'application/javascript; charset=utf-8' },
          { key: 'Cache-Control', value: 'no-cache, no-store, must-revalidate' },
          { key: 'Service-Worker-Allowed', value: '/' },
        ],
      },
      {
        source: '/manifest.webmanifest',
        headers: [{ key: 'Content-Type', value: 'application/manifest+json' }],
      },
    ];
  },
  async rewrites() {
    // Server-side API target. NOTE: Next.js bakes rewrite
    // destinations into the build manifest, so this is resolved at
    // BUILD time, not server start — the Docker builder must receive
    // these as build args (infra/docker/web/Dockerfile) or production
    // silently falls back to localhost:8000. API_PROXY_URL wins,
    // then API_PROXY_HOSTPORT (Render fromService internal hostport),
    // then a non-empty NEXT_PUBLIC_API_URL (legacy direct mode), then
    // local dev. With NEXT_PUBLIC_API_URL='' the browser stays
    // same-origin and this rewrite is the only API hop (C3).
    const apiTarget = (
      process.env.API_PROXY_URL ||
      (process.env.API_PROXY_HOSTPORT ? `http://${process.env.API_PROXY_HOSTPORT}` : '') ||
      process.env.NEXT_PUBLIC_API_URL ||
      'http://localhost:8000'
    ).replace(/\/$/, '');
    return [
      { source: '/api/:path*', destination: `${apiTarget}/api/:path*` },
      // Health probes live at the API root, not under /api.
      { source: '/healthz', destination: `${apiTarget}/healthz` },
      { source: '/readyz', destination: `${apiTarget}/readyz` },
    ];
  },
};

module.exports = nextConfig;
