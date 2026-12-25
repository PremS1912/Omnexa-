'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

import type { MemoryKind, MemoryResponse } from '@omnexa/contracts';

import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  cardClass,
  errorMessage,
  formatDate,
  inputClass,
  labelClass,
  primaryButtonClass,
  secondaryButtonClass,
} from '@/components/ui';
import { apiClient } from '@/lib/api-client';

const KINDS: MemoryKind[] = ['fact', 'preference', 'decision', 'note', 'summary'];
const MEMORY_LIMIT = 100;

export function MemoryPanel() {
  const [items, setItems] = useState<MemoryResponse[] | null>(null);
  const [total, setTotal] = useState(0);
  const [mode, setMode] = useState<'list' | 'search'>('list');
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [content, setContent] = useState('');
  const [kind, setKind] = useState<MemoryKind>('fact');
  const [query, setQuery] = useState('');
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const sequence = useRef(0);

  const clearBusy = useCallback((key: string) => {
    setBusy((prev) => (prev === key ? null : prev));
  }, []);

  const load = useCallback(async () => {
    const mine = ++sequence.current;
    setMode('list');
    try {
      const result = await apiClient.listMemory(MEMORY_LIMIT);
      if (sequence.current !== mine) return;
      setItems(result.items);
      setTotal(result.total);
      setError(null);
    } catch (err) {
      if (sequence.current !== mine) return;
      setError(errorMessage(err, 'Failed to load memory'));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!content.trim()) {
      setActionError('Memory content is required.');
      return;
    }
    if (busy) return;
    setBusy('create');
    setActionError(null);
    setNotice(null);
    try {
      await apiClient.createMemory({ content: content.trim(), kind, source: 'explicit_user' });
      setContent('');
      setNotice('Memory saved.');
      await load();
    } catch (err) {
      setActionError(errorMessage(err, 'Failed to save memory'));
    } finally {
      clearBusy('create');
    }
  };

  const search = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim()) {
      await load();
      return;
    }
    if (busy) return;
    setBusy('search');
    const mine = ++sequence.current;
    try {
      const result = await apiClient.searchMemory(query.trim());
      if (sequence.current !== mine) return;
      setItems(result.items);
      setTotal(result.total);
      setMode('search');
      setError(null);
    } catch (err) {
      if (sequence.current !== mine) return;
      setError(errorMessage(err, 'Memory search failed'));
    } finally {
      clearBusy('search');
    }
  };

  const remove = async (item: MemoryResponse) => {
    setBusy(`delete-${item.id}`);
    setActionError(null);
    setNotice(null);
    try {
      await apiClient.deleteMemory(item.id);
      setNotice('Memory deleted.');
      await load();
    } catch (err) {
      setActionError(errorMessage(err, 'Failed to delete memory'));
    } finally {
      clearBusy(`delete-${item.id}`);
    }
  };

  return (
    <>
      <PageHeader
        title="Memory"
        description="Your explicit memory records (keyword search; scoped to you and your organization)."
      />
      {notice && (
        <p role="status" className="mb-4 text-sm text-green-700 dark:text-green-400">
          {notice}
        </p>
      )}
      {actionError && (
        <div className="mb-4">
          <ErrorState title="Action failed" message={actionError} />
        </div>
      )}

      <form onSubmit={(e) => void create(e)} className={`${cardClass} mb-6 space-y-3`}>
        <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-100">Add memory</h2>
        <div>
          <label htmlFor="memory-content" className={labelClass}>
            Content
          </label>
          <textarea
            id="memory-content"
            required
            rows={3}
            value={content}
            onChange={(e) => setContent(e.target.value)}
            className={inputClass}
            placeholder="e.g. Our launch target is March."
            maxLength={20000}
          />
        </div>
        <div className="flex flex-col sm:flex-row gap-3 sm:items-end">
          <div className="sm:w-48">
            <label htmlFor="memory-kind" className={labelClass}>
              Kind
            </label>
            <select
              id="memory-kind"
              value={kind}
              onChange={(e) => setKind(e.target.value as MemoryKind)}
              className={inputClass}
            >
              {KINDS.map((k) => (
                <option key={k} value={k}>
                  {k}
                </option>
              ))}
            </select>
          </div>
          <button type="submit" disabled={busy === 'create'} className={primaryButtonClass}>
            {busy === 'create' ? 'Saving…' : 'Save memory'}
          </button>
        </div>
      </form>

      <form onSubmit={(e) => void search(e)} className={`${cardClass} mb-6 space-y-3`}>
        <div>
          <label htmlFor="memory-search" className={labelClass}>
            Search memory (keywords)
          </label>
          <input
            id="memory-search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className={inputClass}
            placeholder="e.g. launch"
            maxLength={500}
          />
        </div>
        <div className="flex gap-2">
          <button type="submit" disabled={busy === 'search'} className={primaryButtonClass}>
            {busy === 'search' ? 'Searching…' : 'Search'}
          </button>
          {mode === 'search' && (
            <button
              type="button"
              onClick={() => {
                setQuery('');
                void load();
              }}
              className={secondaryButtonClass}
            >
              Clear search
            </button>
          )}
        </div>
      </form>

      {items === null && !error && <LoadingState label="Loading memory…" />}
      {error && items === null && (
        <ErrorState
          title="Failed to load memory"
          message={error}
          retryLabel="Retry loading memory"
          onRetry={() => void load()}
        />
      )}
      {error && items !== null && (
        <p role="alert" className="mb-4 text-sm text-red-700 dark:text-red-300">
          {error} (showing last known list)
        </p>
      )}
      {items?.length === 0 && (
        <EmptyState
          title={mode === 'search' ? 'No memory matches that search' : 'No memory records yet'}
          hint={
            mode === 'search'
              ? 'Try different keywords, or clear the search.'
              : 'Add your first record above.'
          }
        />
      )}
      {items !== null && items.length > 0 && (
        <>
          <p className="mb-3 text-sm text-slate-600 dark:text-slate-400">
            {mode === 'search'
              ? total >= 100
                ? '100+ match(es) (showing first 100)'
                : `${total} match(es)`
              : `${total} record(s)`}
            {items.length < total ? ` — showing first ${items.length}` : ''}
          </p>
          <ul className="space-y-3" aria-label="Memory records">
            {items.map((item) => (
              <li key={item.id} className={cardClass}>
                <p className="text-sm text-slate-800 dark:text-slate-100 whitespace-pre-wrap">
                  {item.content}
                </p>
                <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-slate-600 dark:text-slate-400">
                  <span className="px-2 py-0.5 rounded-full bg-slate-100 dark:bg-slate-700">
                    {item.kind}
                  </span>
                  <span>source: {item.source}</span>
                  <span>confidence: {item.confidence}</span>
                  <span>{formatDate(item.created_at)}</span>
                  {item.expires_at && <span>expires {formatDate(item.expires_at)}</span>}
                  {confirmDeleteId === item.id ? (
                    <>
                      <button
                        type="button"
                        disabled={busy === `delete-${item.id}`}
                        onClick={() => {
                          setConfirmDeleteId(null);
                          void remove(item);
                        }}
                        aria-label={`Confirm delete memory: ${item.content.slice(0, 40)}`}
                        className={secondaryButtonClass}
                      >
                        Confirm delete
                      </button>
                      <button
                        type="button"
                        onClick={() => setConfirmDeleteId(null)}
                        aria-label="Cancel deleting memory"
                        className={secondaryButtonClass}
                      >
                        Cancel
                      </button>
                    </>
                  ) : (
                    <button
                      type="button"
                      disabled={busy === `delete-${item.id}`}
                      onClick={() => setConfirmDeleteId(item.id)}
                      aria-label={`Delete memory: ${item.content.slice(0, 40)}`}
                      className={secondaryButtonClass}
                    >
                      Delete
                    </button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  );
}
