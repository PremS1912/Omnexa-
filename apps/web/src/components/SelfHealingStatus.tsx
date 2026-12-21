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

/** Only link out to http(s) or same-origin paths, never other schemes. */
function safeGuidanceUrl(url: string | null | undefined): string | null {
  if (!url) return null;
  return url.startsWith('https://') || url.startsWith('http://') || url.startsWith('/')
    ? url
    : null;
}

/** Best-effort one-line summary of an incident object of unknown shape. */
function incidentSummary(incident: Record<string, unknown> | null | undefined): string | null {
  if (!incident) return null;
  const parts: string[] = [];
  for (const key of ['summary', 'message', 'detail', 'error_class', 'status']) {
    const value = incident[key];
    if (typeof value === 'string' && value && !parts.includes(value)) parts.push(value);
  }
  for (const key of ['created_at', 'occurred_at', 'timestamp', 'last_checked_at']) {
    const value = incident[key];
    if (typeof value === 'string' && value) {
      parts.push(formatDate(value));
      break;
    }
  }
  return parts.length > 0 ? parts.join(' · ') : 'Incident recorded';
}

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

  const guidanceUrl = safeGuidanceUrl(data?.guidance_url);
  const lastIncident = incidentSummary(data?.last_incident);

  return (
    <div className={cardClass}>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h3 className="text-lg font-medium text-slate-900 dark:text-slate-100">
          Self-healing (AI provider)
        </h3>
        <button
          type="button"
          onClick={() => void runDiagnosis()}
          disabled={diagnosing || initialLoading}
          className={secondaryButtonClass}
        >
          {diagnosing ? 'Running diagnosis…' : 'Run diagnosis'}
        </button>
      </div>

      {initialLoading ? (
        <div role="status" aria-label="Loading self-healing status">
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
                  ? `Self-healing check failed (showing last known status): ${error}`
                  : `Failed to load self-healing status: ${error}`}
              </p>
              <button
                type="button"
                onClick={() => void load()}
                className="inline-flex items-center min-h-[40px] px-4 py-2.5 bg-red-700 text-white text-sm rounded-lg hover:bg-red-800 transition-colors"
              >
                Retry self-healing status
              </button>
            </div>
          )}

          {data && (
            <>
              {data.owner_action && (
                <div
                  role="alert"
                  className={`mb-4 rounded-lg border p-4 ${
                    data.status === 'down'
                      ? 'bg-red-50 dark:bg-red-900/20 border-red-200 dark:border-red-800'
                      : 'bg-yellow-50 dark:bg-yellow-900/20 border-yellow-200 dark:border-yellow-800'
                  }`}
                >
                  <p
                    className={`text-sm font-medium ${
                      data.status === 'down'
                        ? 'text-red-800 dark:text-red-200'
                        : 'text-yellow-800 dark:text-yellow-200'
                    }`}
                  >
                    Action needed: {data.owner_action}
                  </p>
                  {guidanceUrl && (
                    <a
                      href={guidanceUrl}
                      {...(guidanceUrl.startsWith('/')
                        ? {}
                        : { target: '_blank', rel: 'noopener noreferrer' })}
                      className="mt-2 inline-block text-sm font-medium text-primary-700 dark:text-primary-300 underline"
                    >
                      Open guidance
                    </a>
                  )}
                </div>
              )}

              <div className="space-y-3">
                <Row label="Provider">
                  <span className="font-mono text-sm">{data.provider ?? 'not configured'}</span>
                </Row>
                <Row label="Status">
                  <span
                    className={`px-3 py-1 rounded-full text-sm font-medium ${STATUS_STYLES[data.status]}`}
                  >
                    {data.status}
                  </span>
                </Row>
                {data.detail && (
                  <p className="text-sm text-slate-600 dark:text-slate-400">{data.detail}</p>
                )}
                <Row label="Error class">
                  <span className="font-mono text-sm">{data.error_class ?? 'None'}</span>
                </Row>
                <Row label="Circuit">
                  <span className="font-mono text-sm">{data.circuit_state ?? '—'}</span>
                </Row>
                <Row label="Last checked">
                  <span className="font-mono text-sm">{formatDate(data.last_checked_at)}</span>
                </Row>
                <Row label="Last auto-fix">
                  <span className="text-sm">{data.last_auto_fix ?? 'None yet'}</span>
                </Row>
                {lastIncident && (
                  <Row label="Last incident">
                    <span className="text-sm">{lastIncident}</span>
                  </Row>
                )}
              </div>
            </>
          )}
        </>
      )}
    </div>
  );
}
