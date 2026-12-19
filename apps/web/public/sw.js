/* OMNEXA service worker.
 *
 * Strategy:
 * - Precache the offline essentials individually (one failing icon
 *   must not sink the whole install).
 * - Navigations: network-first with a timeout, falling back to the
 *   cached app shell for that route, then '/', then /offline.html.
 * - Static assets (/_next/static/, /icons/, fonts, images, CSS, JS):
 *   stale-while-revalidate.
 * - Caches are bounded (oldest entries trimmed) and versioned by the
 *   build id passed as ?v= at registration, so each deploy gets a
 *   fresh cache and old ones are deleted on activate.
 * - Updates do NOT skipWaiting on their own: the page shows an
 *   "update available" prompt and posts SKIP_WAITING when accepted.
 * - NEVER cache API traffic (/api/) or anything with an Authorization
 *   header: responses may contain authenticated user data. The cached
 *   navigation shell is the client-rendered app frame (no user data
 *   is server-rendered into it).
 */
const BUILD_ID = new URL(self.location.href).searchParams.get('v') || 'dev';
const CACHE_VERSION = `omnexa-${BUILD_ID}`;
const STATIC_CACHE = `${CACHE_VERSION}-static`;
const SHELL_CACHE = `${CACHE_VERSION}-shell`;
const PRECACHE_URLS = [
  '/offline.html',
  '/manifest.webmanifest',
  '/icons/icon-192.png',
  '/icons/icon-512.png',
  '/icons/icon-maskable-512.png',
  '/icons/apple-touch-icon.png',
];
const MAX_STATIC_ENTRIES = 100;
const MAX_SHELL_ENTRIES = 12;
const NAVIGATION_TIMEOUT_MS = 4000;

async function trimCache(cacheName, maxEntries) {
  const cache = await caches.open(cacheName);
  const keys = await cache.keys();
  if (keys.length <= maxEntries) return;
  // Cache keys are in insertion order: drop the oldest.
  await Promise.all(keys.slice(0, keys.length - maxEntries).map((key) => cache.delete(key)));
}

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(STATIC_CACHE).then((cache) =>
      // Resilient precache: settle each URL independently.
      Promise.allSettled(PRECACHE_URLS.map((url) => cache.add(url)))
    )
    // No skipWaiting here: updates wait for the user's prompt.
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => key !== STATIC_CACHE && key !== SHELL_CACHE)
            .map((key) => caches.delete(key))
        )
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener('message', (event) => {
  if (event.data && event.data.type === 'SKIP_WAITING') {
    self.skipWaiting();
  }
});

function isCacheableStatic(url) {
  return (
    url.pathname.startsWith('/_next/static/') ||
    url.pathname.startsWith('/icons/') ||
    /\.(?:css|js|woff2?|png|jpe?g|svg|webp|ico)$/.test(url.pathname)
  );
}

function fetchWithTimeout(request, timeoutMs) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  return fetch(request, { signal: controller.signal }).finally(() => clearTimeout(timer));
}

async function handleNavigation(request) {
  const shell = await caches.open(SHELL_CACHE);
  try {
    const response = await fetchWithTimeout(request, NAVIGATION_TIMEOUT_MS);
    if (response.ok) {
      // Keep the app shell for offline revisits (bounded).
      shell
        .put(request, response.clone())
        .then(() => trimCache(SHELL_CACHE, MAX_SHELL_ENTRIES))
        .catch(() => undefined);
    }
    return response;
  } catch {
    const cachedPage = await shell.match(request, { ignoreSearch: true });
    if (cachedPage) return cachedPage;
    const cachedRoot = await shell.match('/');
    if (cachedRoot) return cachedRoot;
    const staticCache = await caches.open(STATIC_CACHE);
    const offline = await staticCache.match('/offline.html');
    return offline || Response.error();
  }
}

self.addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.method !== 'GET') return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  // Authenticated/API responses are never cached.
  if (url.pathname.startsWith('/api/') || request.headers.has('authorization')) return;

  if (request.mode === 'navigate') {
    event.respondWith(handleNavigation(request));
    return;
  }

  if (isCacheableStatic(url)) {
    event.respondWith(
      caches.open(STATIC_CACHE).then(async (cache) => {
        const cached = await cache.match(request);
        const network = fetch(request)
          .then((response) => {
            if (response.ok) {
              cache
                .put(request, response.clone())
                .then(() => trimCache(STATIC_CACHE, MAX_STATIC_ENTRIES))
                .catch(() => undefined);
            }
            return response;
          })
          .catch(() => cached);
        return cached || network;
      })
    );
  }
});
