'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

import type { JobListResponse, JobStatus } from '@omnexa/contracts';

import { ApiError, apiClient, isAbortError } from '@/lib/api-client';

interface JobsListProps {
  onUnauthorized?: () => void;
}

const PAGE_SIZE = 20;
const POLL_MS = 30_000;
const MAX_PAGES = 25;

export function JobsList({ onUnauthorized }: JobsListProps = {}) {
  const [jobs, setJobs] = useState<JobListResponse['items'] | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pagination, setPagination] = useState<{
    nextCursor: string | null;
    hasMore: boolean;
  }>({ nextCursor: null, hasMore: false });
  const pagesLoaded = useRef(0);
  const sequence = useRef(0);

  const fetchFirstPage = useCallback(async () => {
    const mine = ++sequence.current;
    try {
      setLoading(true);
      const response = await apiClient.getJobs({ limit: PAGE_SIZE });
      if (sequence.current !== mine) return;
      setJobs(response.items);
      setPagination({
        nextCursor: response.next_cursor ?? null,
        hasMore: response.has_more,
      });
      pagesLoaded.current = 1;
      setError(null);
    } catch (err) {
      if (sequence.current !== mine || isAbortError(err)) return;
      if (err instanceof ApiError && err.status === 401) {
        onUnauthorized?.();
        return;
      }
      // Keep any already-loaded jobs; the error is shown alongside.
      setError(err instanceof Error ? err.message : 'Failed to fetch jobs');
    } finally {
      if (sequence.current === mine) setLoading(false);
    }
  }, [onUnauthorized]);

  const loadMore = useCallback(async () => {
    if (!pagination.nextCursor || loadingMore || pagesLoaded.current >= MAX_PAGES) return;
    const mine = ++sequence.current;
    try {
      setLoadingMore(true);
      const response = await apiClient.getJobs({
        cursor: pagination.nextCursor,
        limit: PAGE_SIZE,
      });
      if (sequence.current !== mine) return;
      // Append, de-duplicated by id (pages can overlap while jobs run).
      setJobs((prev) => {
        const seen = new Set((prev ?? []).map((job) => job.id));
        return [...(prev ?? []), ...response.items.filter((job) => !seen.has(job.id))];
      });
      setPagination({
        nextCursor: response.next_cursor ?? null,
        hasMore: response.has_more,
      });
      pagesLoaded.current += 1;
      setError(null);
    } catch (err) {
      if (sequence.current !== mine || isAbortError(err)) return;
      if (err instanceof ApiError && err.status === 401) {
        onUnauthorized?.();
        return;
      }
      setError(err instanceof Error ? err.message : 'Failed to fetch jobs');
    } finally {
      if (sequence.current === mine) setLoadingMore(false);
    }
  }, [pagination.nextCursor, loadingMore, onUnauthorized]);

  useEffect(() => {
    void fetchFirstPage();
    const interval = setInterval(() => {
      // Polling refreshes the first page only; once the user has
      // paged further, don't yank their place away.
      if (pagesLoaded.current <= 1) void fetchFirstPage();
    }, POLL_MS);
    return () => clearInterval(interval);
  }, [fetchFirstPage]);

  const getStatusColor = (status: JobStatus) => {
    switch (status) {
      case 'completed':
        return 'bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-400';
      case 'failed':
        return 'bg-red-100 text-red-800 dark:bg-red-900/30 dark:text-red-400';
      case 'running':
        return 'bg-blue-100 text-blue-800 dark:bg-blue-900/30 dark:text-blue-400';
      case 'queued':
        return 'bg-yellow-100 text-yellow-800 dark:bg-yellow-900/30 dark:text-yellow-400';
      case 'cancelled':
        return 'bg-slate-100 text-slate-800 dark:bg-slate-700 dark:text-slate-300';
      default:
        return 'bg-slate-100 text-slate-800 dark:bg-slate-700 dark:text-slate-300';
    }
  };

  if (loading && jobs === null) {
    return (
      <div
        role="status"
        aria-label="Loading jobs"
        className="bg-white dark:bg-slate-800 rounded-lg border border-slate-200 dark:border-slate-700 p-6"
      >
        <div aria-hidden="true" className="animate-pulse space-y-4">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-16 bg-slate-200 dark:bg-slate-700 rounded"></div>
          ))}
        </div>
      </div>
    );
  }

  if (error && jobs === null) {
    return (
      <div
        role="alert"
        className="bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg p-6"
      >
        <p className="text-red-700 dark:text-red-300">Failed to load jobs: {error}</p>
        <button
          type="button"
          onClick={() => void fetchFirstPage()}
          className="mt-4 inline-flex items-center min-h-[40px] px-4 py-2.5 bg-red-700 text-white text-sm rounded-lg hover:bg-red-800 transition-colors"
        >
          Retry loading jobs
        </button>
      </div>
    );
  }

  const rows = jobs ?? [];

  return (
    <div>
      {error && (
        <div
          role="alert"
          className="mb-4 bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg p-4 flex flex-wrap items-center gap-3"
        >
          <p className="text-sm text-red-700 dark:text-red-300">
            Could not refresh jobs (showing last known list): {error}
          </p>
          <button
            type="button"
            onClick={() => void fetchFirstPage()}
            className="inline-flex items-center min-h-[40px] px-4 py-2.5 bg-red-700 text-white text-sm rounded-lg hover:bg-red-800 transition-colors"
          >
            Retry loading jobs
          </button>
        </div>
      )}
      <div className="bg-white dark:bg-slate-800 rounded-lg border border-slate-200 dark:border-slate-700 overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full">
            <caption className="sr-only">Jobs</caption>
            <thead className="bg-slate-50 dark:bg-slate-800/50">
              <tr>
                {['ID', 'Type', 'Status', 'Created', 'Updated', 'Progress'].map((heading) => (
                  <th
                    key={heading}
                    scope="col"
                    className="px-4 py-3 text-left text-xs font-medium text-slate-600 dark:text-slate-400 uppercase tracking-wider"
                  >
                    {heading}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-700">
              {rows.length === 0 ? (
                <tr>
                  <td
                    colSpan={6}
                    className="px-4 py-8 text-center text-slate-600 dark:text-slate-400"
                  >
                    No jobs found
                  </td>
                </tr>
              ) : (
                rows.map((job) => (
                  <tr key={job.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/50">
                    <td className="px-4 py-3 font-mono text-sm text-slate-900 dark:text-slate-100">
                      {job.id.slice(0, 8)}…
                    </td>
                    <td className="px-4 py-3 text-sm text-slate-700 dark:text-slate-300">
                      {job.type}
                    </td>
                    <td className="px-4 py-3">
                      <span
                        className={`px-2 py-1 rounded-full text-xs font-medium ${getStatusColor(job.status)}`}
                      >
                        {job.status}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-sm text-slate-600 dark:text-slate-400 font-mono">
                      {new Date(job.created_at).toLocaleString()}
                    </td>
                    <td className="px-4 py-3 text-sm text-slate-600 dark:text-slate-400 font-mono">
                      {new Date(job.updated_at).toLocaleString()}
                    </td>
                    <td className="px-4 py-3">
                      {job.progress !== null && job.progress !== undefined && (
                        <div
                          role="progressbar"
                          aria-label={`Job ${job.id.slice(0, 8)} progress`}
                          aria-valuenow={job.progress}
                          aria-valuemin={0}
                          aria-valuemax={100}
                          className="w-32 h-2 bg-slate-200 dark:bg-slate-700 rounded-full overflow-hidden"
                        >
                          <div
                            className="h-full bg-primary-500 transition-all duration-300"
                            style={{ width: `${Math.min(100, Math.max(0, job.progress))}%` }}
                          />
                        </div>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
        {pagination.hasMore && pagesLoaded.current < MAX_PAGES && (
          <div className="px-4 py-3 border-t border-slate-200 dark:border-slate-700">
            <button
              type="button"
              onClick={() => void loadMore()}
              disabled={loadingMore}
              className="w-full inline-flex items-center justify-center min-h-[40px] px-4 py-2.5 bg-primary-600 text-white text-sm rounded-lg hover:bg-primary-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
            >
              {loadingMore ? 'Loading…' : 'Load More'}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
