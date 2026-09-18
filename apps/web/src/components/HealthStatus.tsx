'use client';

import { useEffect, useState } from 'react';

import type { HealthResponse, ReadinessResponse } from '@omnexa/contracts';

import { apiClient } from '@/lib/api-client';

interface HealthData {
  health: HealthResponse | null;
  readiness: ReadinessResponse | null;
  loading: boolean;
  error: string | null;
}

export function HealthStatus() {
  const [data, setData] = useState<HealthData>({
    health: null,
    readiness: null,
    loading: true,
    error: null,
  });

  const fetchHealth = async () => {
    try {
      setData((prev) => ({ ...prev, loading: true, error: null }));
      const [health, readiness] = await Promise.all([
        apiClient.getHealth(),
        apiClient.getReadiness(),
      ]);
      setData({ health, readiness, loading: false, error: null });
    } catch (err) {
      setData((prev) => ({
        ...prev,
        loading: false,
        error: err instanceof Error ? err.message : 'Failed to fetch health status',
      }));
    }
  };

  useEffect(() => {
    void fetchHealth();
    const interval = setInterval(() => {
      void fetchHealth();
    }, 30000);
    return () => clearInterval(interval);
  }, []);

  if (data.loading) {
    return (
      <div className="grid gap-4 md:grid-cols-2">
        <div className="bg-white dark:bg-slate-800 rounded-lg border border-slate-200 dark:border-slate-700 p-6">
          <h3 className="text-lg font-medium text-slate-900 dark:text-slate-100 mb-4">
            Liveness (healthz)
          </h3>
          <div className="animate-pulse h-8 w-48 bg-slate-200 dark:bg-slate-700 rounded" />
        </div>
        <div className="bg-white dark:bg-slate-800 rounded-lg border border-slate-200 dark:border-slate-700 p-6">
          <h3 className="text-lg font-medium text-slate-900 dark:text-slate-100 mb-4">
            Readiness (readyz)
          </h3>
          <div className="animate-pulse h-8 w-64 bg-slate-200 dark:bg-slate-700 rounded" />
        </div>
      </div>
    );
  }

  if (data.error) {
    return (
      <div className="bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg p-6">
        <div className="flex items-center gap-3 text-red-700 dark:text-red-300">
          <svg className="w-5 h-5" fill="currentColor" viewBox="0 0 20 20">
            <path
              fillRule="evenodd"
              d="M10 18a8 8 0 100-16 8 8 0 000 16zM8.707 7.293a1 1 0 00-1.414 1.414L8.586 10l-1.293 1.293a1 1 0 101.414 1.414L10 11.414l1.293 1.293a1 1 0 001.414-1.414L11.414 10l1.293-1.293a1 1 0 00-1.414-1.414L10 8.586 8.707 7.293z"
              clipRule="evenodd"
            />
          </svg>
          <p>Failed to load health status: {data.error}</p>
        </div>
        <button
          onClick={() => {
            void fetchHealth();
          }}
          className="mt-4 px-4 py-2 bg-red-600 text-white rounded hover:bg-red-700 transition-colors"
        >
          Retry
        </button>
      </div>
    );
  }

  const health = data.health;
  const readiness = data.readiness;

  const getStatusColor = (status: string) => {
    switch (status) {
      case 'healthy':
        return 'bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-400';
      case 'degraded':
        return 'bg-yellow-100 text-yellow-800 dark:bg-yellow-900/30 dark:text-yellow-400';
      case 'unhealthy':
        return 'bg-red-100 text-red-800 dark:bg-red-900/30 dark:text-red-400';
      default:
        return 'bg-slate-100 text-slate-800 dark:bg-slate-700 dark:text-slate-300';
    }
  };

  return (
    <div className="grid gap-4 md:grid-cols-2">
      <div className="bg-white dark:bg-slate-800 rounded-lg border border-slate-200 dark:border-slate-700 p-6">
        <h3 className="text-lg font-medium text-slate-900 dark:text-slate-100 mb-4">
          Liveness (healthz)
        </h3>
        {health && (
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
        )}
      </div>

      <div className="bg-white dark:bg-slate-800 rounded-lg border border-slate-200 dark:border-slate-700 p-6">
        <h3 className="text-lg font-medium text-slate-900 dark:text-slate-100 mb-4">
          Readiness (readyz)
        </h3>
        {readiness && (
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
                <h4 className="text-sm font-medium text-slate-700 dark:text-slate-300">Checks</h4>
                <ul className="space-y-1">
                  {readiness.checks.map((check) => (
                    <li key={check.name} className="flex items-center justify-between text-sm">
                      <span className="text-slate-600 dark:text-slate-400">{check.name}</span>
                      <span
                        className={`px-2 py-0.5 rounded text-xs font-medium ${
                          check.status === 'pass'
                            ? 'bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-400'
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
        )}
      </div>
    </div>
  );
}
