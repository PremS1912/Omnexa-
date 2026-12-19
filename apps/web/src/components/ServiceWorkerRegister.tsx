'use client';

import { useEffect, useState } from 'react';

/**
 * Registers the service worker in production builds only, versioned
 * by build id so each deploy gets fresh caches. When an update is
 * waiting, shows a prompt; accepting posts SKIP_WAITING and reloads
 * once the new worker takes control.
 */
export function ServiceWorkerRegister() {
  const [waitingWorker, setWaitingWorker] = useState<ServiceWorker | null>(null);
  const [dismissed, setDismissed] = useState(false);

  useEffect(() => {
    if (process.env.NODE_ENV !== 'production') return;
    if (!('serviceWorker' in navigator)) return;

    let reloading = false;
    const onControllerChange = () => {
      if (reloading) return;
      reloading = true;
      window.location.reload();
    };
    navigator.serviceWorker.addEventListener('controllerchange', onControllerChange);

    const buildId = process.env.NEXT_PUBLIC_BUILD_ID ?? 'dev';
    navigator.serviceWorker
      .register(`/sw.js?v=${encodeURIComponent(buildId)}`, { scope: '/' })
      .then((registration) => {
        if (registration.waiting && navigator.serviceWorker.controller) {
          setWaitingWorker(registration.waiting);
        }
        registration.addEventListener('updatefound', () => {
          const installing = registration.installing;
          if (!installing) return;
          installing.addEventListener('statechange', () => {
            if (installing.state === 'installed' && navigator.serviceWorker.controller) {
              setWaitingWorker(installing);
            }
          });
        });
      })
      .catch(() => {
        // Offline support is best-effort; the app works without it.
      });

    return () => {
      navigator.serviceWorker.removeEventListener('controllerchange', onControllerChange);
    };
  }, []);

  if (!waitingWorker || dismissed) return null;

  return (
    <div
      role="status"
      className="fixed bottom-4 left-4 right-4 sm:left-auto sm:right-4 sm:max-w-sm z-50 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 p-4 shadow-lg"
    >
      <p className="text-sm text-slate-800 dark:text-slate-100">
        A new version of OMNEXA is available.
      </p>
      <div className="mt-3 flex gap-2">
        <button
          type="button"
          onClick={() => waitingWorker.postMessage({ type: 'SKIP_WAITING' })}
          className="inline-flex items-center min-h-[40px] px-4 py-2.5 bg-primary-600 hover:bg-primary-700 text-white text-sm font-medium rounded-lg transition-colors"
        >
          Update now
        </button>
        <button
          type="button"
          onClick={() => setDismissed(true)}
          className="inline-flex items-center min-h-[40px] px-3 py-2 text-sm font-medium text-slate-700 dark:text-slate-200 border border-slate-300 dark:border-slate-600 rounded-lg transition-colors"
        >
          Later
        </button>
      </div>
    </div>
  );
}
