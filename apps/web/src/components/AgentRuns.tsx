'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

import type { AgentRunResponse } from '@omnexa/contracts';

import { DelegationTree } from '@/components/DelegationTree';
import { ApiError, apiClient, isAbortError } from '@/lib/api-client';

interface AgentRunsProps {
  onUnauthorized?: () => void;
}

const RUNS_LIMIT = 50;
const POLL_MS = 15_000;
const ACTIVE_STATUSES = new Set(['queued', 'running', 'pending']);

export function AgentRuns({ onUnauthorized }: AgentRunsProps = {}) {
  const [runs, setRuns] = useState<AgentRunResponse[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const sequence = useRef(0);

  const fetchRuns = useCallback(async () => {
    const mine = ++sequence.current;
    try {
      const result = await apiClient.getAgentRuns(RUNS_LIMIT);
      if (sequence.current !== mine) return;
      setRuns(result);
      setError(null);
    } catch (err) {
      if (sequence.current !== mine || isAbortError(err)) return;
      if (err instanceof ApiError && err.status === 401) {
        onUnauthorized?.();
        return;
      }
      setError(err instanceof Error ? err.message : 'Failed to fetch agent runs');
    }
  }, [onUnauthorized]);

  useEffect(() => {
    void fetchRuns();
  }, [fetchRuns]);

  // Poll while any run is active so statuses don't go stale.
  const hasActive = runs?.some((run) => ACTIVE_STATUSES.has(run.status)) ?? false;
  useEffect(() => {
    if (!hasActive) return;
    const interval = setInterval(() => {
      void fetchRuns();
    }, POLL_MS);
    return () => clearInterval(interval);
  }, [hasActive, fetchRuns]);

  if (runs === null && !error) {
    return (
      <p role="status" className="text-sm text-slate-600 dark:text-slate-400">
        Loading agent runs…
      </p>
    );
  }
  if (error && runs === null) {
    return (
      <div
        role="alert"
        className="bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg p-6"
      >
        <p className="text-red-700 dark:text-red-300">Failed to load agent runs: {error}</p>
        <button
          type="button"
          onClick={() => void fetchRuns()}
          className="mt-4 inline-flex items-center min-h-[40px] px-4 py-2.5 bg-red-700 text-white text-sm rounded-lg hover:bg-red-800 transition-colors"
        >
          Retry loading agent runs
        </button>
      </div>
    );
  }
  return (
    <div>
      {error && (
        <p role="alert" className="mb-3 text-sm text-red-700 dark:text-red-300">
          Could not refresh agent runs (showing last known list): {error}
        </p>
      )}
      <div className="bg-white dark:bg-slate-800 rounded-lg border border-slate-200 dark:border-slate-700 p-6 overflow-x-auto">
        <DelegationTree runs={runs ?? []} />
        {(runs?.length ?? 0) >= RUNS_LIMIT && (
          <p className="mt-3 text-xs text-slate-600 dark:text-slate-400">
            Showing the {RUNS_LIMIT} most recent runs.
          </p>
        )}
      </div>
    </div>
  );
}
