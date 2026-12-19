'use client';

import { useCallback, useEffect, useState } from 'react';

import type { AgentRunResponse } from '@omnexa/contracts';

import { DelegationTree } from '@/components/DelegationTree';
import { ApiError, apiClient } from '@/lib/api-client';

interface AgentRunsProps {
  onUnauthorized?: () => void;
}

export function AgentRuns({ onUnauthorized }: AgentRunsProps = {}) {
  const [runs, setRuns] = useState<AgentRunResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchRuns = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      setRuns(await apiClient.getAgentRuns());
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        onUnauthorized?.();
        return;
      }
      setError(err instanceof Error ? err.message : 'Failed to fetch agent runs');
    } finally {
      setLoading(false);
    }
  }, [onUnauthorized]);

  useEffect(() => {
    void fetchRuns();
  }, [fetchRuns]);

  if (loading) {
    return <p className="text-sm text-slate-500 dark:text-slate-400">Loading agent runs…</p>;
  }
  if (error) {
    return (
      <div className="bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg p-6">
        <p className="text-red-700 dark:text-red-300">Failed to load agent runs: {error}</p>
        <button
          onClick={() => {
            void fetchRuns();
          }}
          className="mt-4 px-4 py-2 bg-red-600 text-white rounded hover:bg-red-700 transition-colors"
        >
          Retry
        </button>
      </div>
    );
  }
  return (
    <div className="bg-white dark:bg-slate-800 rounded-lg border border-slate-200 dark:border-slate-700 p-6 overflow-x-auto">
      <DelegationTree runs={runs} />
    </div>
  );
}
