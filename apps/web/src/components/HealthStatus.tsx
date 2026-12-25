'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

import type { HealthResponse, ReadinessResponse } from '@omnexa/contracts';

import { apiClient, isAbortError } from '@/lib/api-client';

interface HealthData {
  health: HealthResponse | null;
  readiness: ReadinessResponse | null;
  /** True only until the first successful load (skeleton). */
  initialLoading: boolean;
  error: string | null;
}

const POLL_MS = 30_000;

export function HealthStatus() {
  const [data, setData] = useState<HealthData>({
    health: null,
    readiness: null,
    initialLoading: true,
    error: null,
  });
  const sequence = useRef(0);
  const abortRef = useRef<AbortController | null>(null);

  const fetchHealth = useCallback(async () => {
    const mine = ++sequence.current;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    // Each probe settles independently: one failing must not blank
    // the other, and a failed refresh keeps the last good data.
    const [healthResult, readinessResult] = await Promise.allSettled([
      apiClient.getHealth({ signal: controller.signal }),
      apiClient.getReadiness({ signal: controller.signal }),
    ]);
    if (sequence.current !== mine) return;
    if (
      (healthResult.status === 'rejected' && isAbortError(healthResult.reason)) ||
      (readinessResult.status === 'rejected' && isAbortError(readinessResult.reason))
    ) {
      return;
    }
    setData((prev) => {
      const health = healthResult.status === 'fulfilled' ? healthResult.value : prev.health;
      const readiness =
        readinessResult.status === 'fulfilled' ? readinessResult.value : prev.readiness;
      const failures = [healthResult, readinessResult].filter(
        (r): r is PromiseRejectedResult => r.status === 'rejected'
      );
      return {
        health,
        readiness,
        initialLoading: false,
        error:
          failures.length > 0
            ? failures[0]?.reason instanceof Error
              ? failures[0].reason.message
              : 'Failed to fetch health status'
            : null,
      };
    });
  }, []);

  useEffect(() => {
    void fetchHealth();
    const interval = setInterval(() => {
      void fetchHealth();
    }, POLL_MS);
    return () => {
      clearInterval(interval);
      abortRef.current?.abort();
    };
  }, [fetchHealth]);

  const getStatusColor = (status: string) => {
    switch (status) {
      case 'healthy':
      case 'ready':
        return 'bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-400';
      case 'degraded':
        return 'bg-yellow-100 text-yellow-800 dark:bg-yellow-900/30 dark:text-yellow-400';
      case 'unhealthy':
      case 'not_ready':
        return 'bg-red-100 text-red-800 dark:bg-red-900/30 dark:text-red-400';
      default:
        return 'bg-slate-100 text-slate-800 dark:bg-slate-700 dark:text-slate-300';
    }
  };

  if (data.initialLoading) {
    return (
      <div className="grid gap-4 md:grid-cols-2" role="status" aria-label="Loading health status">
        <div className="bg-white dark:bg-slate-800 rounded-lg border border-slate-200 dark:border-slate-700 p-6">
          <h3 className="text-lg font-medium text-slate-900 dark:text-slate-100 mb-4">
            Liveness (healthz)
          </h3>
          <div
            aria-hidden="true"
            className="animate-pulse h-8 w-48 bg-slate-200 dark:bg-slate-700 rounded"
          />
        </div>
        <div className="bg-white dark:bg-slate-800 rounded-lg border border-slate-200 dark:border-slate-700 p-6">
          <h3 className="text-lg font-medium text-slate-900 dark:text-slate-100 mb-4">
            Readiness (readyz)
          </h3>
          <div
            aria-hidden="true"
            className="animate-pulse h-8 w-64 bg-slate-200 dark:bg-slate-700 rounded"
          />
        </div>
      </div>
    );
  }

  const { health, readiness, error } = data;
  const hasData = health !== null || readiness !== null;

  return (
    <div>
      {error && (
        <div
          role="alert"
          className="mb-4 bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg p-4 flex flex-wrap items-center gap-3"
        >
          <p className="text-sm text-red-700 dark:text-red-300">
            {hasData
              ? `Health refresh failed (showing last known status): ${error}`
              : `Failed to load health status: ${error}`}
          </p>
          <button
            type="button"
            onClick={() => void fetchHealth()}
            className="inline-flex items-center min-h-[40px] px-4 py-2.5 bg-red-700 text-white text-sm rounded-lg hover:bg-red-800 transition-colors"
          >
            Retry health status
          </button>
        </div>
      )}
      {hasData && (
        <div className="grid gap-4 md:grid-cols-2">
          <div className="bg-white dark:bg-slate-800 rounded-lg border border-slate-200 dark:border-slate-700 p-6">
            <h3 className="text-lg font-medium text-slate-900 dark:text-slate-100 mb-4">
              Liveness (healthz)
            </h3>
            {health ? (
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-slate-600 dark:text-slate-400">Status</span>
                  <span
                    className={`px-3 py-1 rounded-full text-sm font-medium ${getStatusColor(health.status)}`}
                  >
                    {health.status}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-slate-600 dark:text-slate-400">Timestamp</span>
                  <span className="font-mono text-sm">
                    {new Date(health.timestamp).toLocaleString()}
                  </span>
                </div>
                {health.version && (
                  <div className="flex items-center justify-between">
                    <span className="text-slate-600 dark:text-slate-400">Version</span>
                    <span className="font-mono text-sm">{health.version}</span>
                  </div>
                )}
              </div>
            ) : (
              <p className="text-sm text-slate-600 dark:text-slate-400">Unavailable.</p>
            )}
          </div>

          <div className="bg-white dark:bg-slate-800 rounded-lg border border-slate-200 dark:border-slate-700 p-6">
            <h3 className="text-lg font-medium text-slate-900 dark:text-slate-100 mb-4">
              Readiness (readyz)
            </h3>
            {readiness ? (
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-slate-600 dark:text-slate-400">Status</span>
                  <span
                    className={`px-3 py-1 rounded-full text-sm font-medium ${getStatusColor(readiness.status)}`}
                  >
                    {readiness.status}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-slate-600 dark:text-slate-400">Timestamp</span>
                  <span className="font-mono text-sm">
                    {new Date(readiness.timestamp).toLocaleString()}
                  </span>
                </div>
                {readiness.checks && readiness.checks.length > 0 && (
                  <div className="space-y-2 pt-2 border-t border-slate-200 dark:border-slate-700">
                    <h4 className="text-sm font-medium text-slate-700 dark:text-slate-300">
                      Checks
                    </h4>
                    <ul className="space-y-1">
                      {readiness.checks.map((check) => (
                        <li key={check.name} className="flex items-center justify-between text-sm">
                          <span className="text-slate-600 dark:text-slate-400">{check.name}</span>
                          <span
                            className={`px-2 py-0.5 rounded text-xs font-medium ${
                              check.status === 'pass'
                                ? 'bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-400'
                                : check.status === 'degraded'
                                  ? 'bg-yellow-100 text-yellow-800 dark:bg-yellow-900/30 dark:text-yellow-400'
                                  : 'bg-red-100 text-red-800 dark:bg-red-900/30 dark:text-red-400'
                            }`}
                          >
                            {check.status}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            ) : (
              <p className="text-sm text-slate-600 dark:text-slate-400">Unavailable.</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
