'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';

import { cardClass, errorMessage, formatDate, secondaryButtonClass } from '@/components/ui';
import { apiClient, isAbortError } from '@/lib/api-client';
import type { SelfHealingStatus as SelfHealingStatusData } from '@/lib/api-client';

const STATUS_STYLES: Record<SelfHealingStatusData['status'], string> = {
  healthy: 'bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-400',
  degraded: 'bg-yellow-100 text-yellow-800 dark:bg-yellow-900/30 dark:text-yellow-400',
  down: 'bg-red-100 text-red-800 dark:bg-red-900/30 dark:text-red-400',
  unknown: 'bg-slate-100 text-slate-800 dark:bg-slate-700 dark:text-slate-300',
};

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4">
      <span className="text-slate-600 dark:text-slate-400">{label}</span>
      <span className="text-right">{children}</span>
    </div>
  );
}

export function SelfHealingStatus() {
  const [data, setData] = useState<SelfHealingStatusData | null>(null);
  const [initialLoading, setInitialLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [diagnosing, setDiagnosing] = useState(false);
  const sequence = useRef(0);
  const abortRef = useRef<AbortController | null>(null);

  const load = useCallback(async () => {
    const mine = ++sequence.current;
    setDiagnosing(false);
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const status = await apiClient.getSelfHealingStatus({ signal: controller.signal });
      if (sequence.current !== mine) return;
      setData(status);
      setError(null);
    } catch (err) {
      if (sequence.current !== mine || isAbortError(err)) return;
      // Keep any last good status on screen; only the error is new.
      setError(errorMessage(err, 'Failed to fetch self-healing status'));
    } finally {
      if (sequence.current === mine) setInitialLoading(false);
    }
  }, []);

  // Fetch on mount: the dashboard is the app-open / post-login surface,
  // so a broken AI provider (e.g. OmniRoute onboarding) is surfaced
  // immediately instead of only when a chat request fails.
  useEffect(() => {
    void load();
    return () => {
      sequence.current += 1;
      abortRef.current?.abort();
    };
  }, [load]);

  const runDiagnosis = useCallback(async () => {
    const mine = ++sequence.current;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setDiagnosing(true);
    try {
      const result = await apiClient.diagnoseSelfHealing({ signal: controller.signal });
      if (sequence.current !== mine) return;
      setData({
        ...result,
        // The diagnose response carries `incident`; show it as the
        // last incident unless the backend already populated that.
        last_incident: result.last_incident ?? result.incident ?? null,
      });
      setError(null);
    } catch (err) {
      if (sequence.current !== mine || isAbortError(err)) return;
      setError(errorMessage(err, 'Diagnosis failed'));
    } finally {
      if (sequence.current === mine) {
        setDiagnosing(false);
        setInitialLoading(false);
      }
    }
  }, []);

  return (
    <div className={cardClass}>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h3 className="text-lg font-medium text-slate-900 dark:text-slate-100">
          AI service status
        </h3>
        <button
          type="button"
          onClick={() => void runDiagnosis()}
          disabled={diagnosing || initialLoading}
          className={secondaryButtonClass}
        >
          {diagnosing ? 'Checking…' : 'Check again'}
        </button>
      </div>

      {initialLoading ? (
        <div role="status" aria-label="Loading AI service status">
          <div
            aria-hidden="true"
            className="animate-pulse h-8 w-48 bg-slate-200 dark:bg-slate-700 rounded"
          />
        </div>
      ) : (
        <>
          {error && (
            <div
              role="alert"
              className="mb-4 bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg p-4 flex flex-wrap items-center gap-3"
            >
              <p className="text-sm text-red-700 dark:text-red-300">
                {data
                  ? `Check failed (showing last known status): ${error}`
                  : `Failed to load AI service status: ${error}`}
              </p>
              <button
                type="button"
                onClick={() => void load()}
                className="inline-flex items-center min-h-[40px] px-4 py-2.5 bg-red-700 text-white text-sm rounded-lg hover:bg-red-800 transition-colors"
              >
                Retry
              </button>
            </div>
          )}

          {data && (
            <>
              {data.status !== 'healthy' && (
                <div
                  role="alert"
                  className="mb-4 rounded-lg border p-4 bg-yellow-50 dark:bg-yellow-900/20 border-yellow-200 dark:border-yellow-800"
                >
                  <p className="text-sm font-medium text-yellow-800 dark:text-yellow-200">
                    AI replies are temporarily unavailable. The rest of OMNEXA still works.
                  </p>
                </div>
              )}

              <div className="space-y-3">
                <Row label="Status">
                  <span
                    className={`px-3 py-1 rounded-full text-sm font-medium ${STATUS_STYLES[data.status]}`}
                  >
                    {data.status}
                  </span>
                </Row>
                <Row label="Last checked">
                  <span className="font-mono text-sm">{formatDate(data.last_checked_at)}</span>
                </Row>
              </div>
            </>
          )}
        </>
      )}
    </div>
  );
}
