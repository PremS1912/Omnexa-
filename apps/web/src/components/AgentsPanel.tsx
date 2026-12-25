'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

import type {
  AgentDefinitionResponse,
  AgentRunResponse,
  AgentStepResponse,
  DelegationResponse,
} from '@omnexa/contracts';

import { DelegationTree } from '@/components/DelegationTree';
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

const AGENTS_LIMIT = 50;
const RUNS_LIMIT = 50;
const ACTIVE_STATUSES = new Set(['queued', 'running', 'pending']);

interface RunDetail {
  run: AgentRunResponse;
  children: AgentRunResponse[];
  delegations: DelegationResponse[];
  steps: AgentStepResponse[];
}

export function AgentsPanel() {
  const [agents, setAgents] = useState<AgentDefinitionResponse[] | null>(null);
  const [runs, setRuns] = useState<AgentRunResponse[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [newName, setNewName] = useState('');
  const [newPurpose, setNewPurpose] = useState('');
  const [goals, setGoals] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [detail, setDetail] = useState<RunDetail | null>(null);
  const loadSeq = useRef(0);
  const detailSeq = useRef(0);

  const clearBusy = useCallback((key: string) => {
    setBusy((prev) => (prev === key ? null : prev));
  }, []);

  const load = useCallback(async () => {
    const mine = ++loadSeq.current;
    try {
      const [agentList, runList] = await Promise.all([
        apiClient.listAgents(AGENTS_LIMIT),
        apiClient.getAgentRuns(RUNS_LIMIT),
      ]);
      if (loadSeq.current !== mine) return;
      setAgents(agentList);
      setRuns(runList);
      setError(null);
    } catch (err) {
      if (loadSeq.current !== mine) return;
      setError(errorMessage(err, 'Failed to load agents'));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const createAgent = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim()) {
      setActionError('Agent name is required.');
      return;
    }
    if (busy) return;
    setBusy('create');
    setActionError(null);
    setNotice(null);
    try {
      const created = await apiClient.createAgent({
        name: newName.trim(),
        purpose: newPurpose.trim() || undefined,
      });
      setNewName('');
      setNewPurpose('');
      setNotice(`Agent “${created.name}” created.`);
      await load();
    } catch (err) {
      setActionError(errorMessage(err, 'Failed to create agent'));
    } finally {
      clearBusy('create');
    }
  };

  const startRun = async (agent: AgentDefinitionResponse) => {
    if (busy) return;
    setBusy(`run-${agent.id}`);
    setActionError(null);
    setNotice(null);
    try {
      const run = await apiClient.startAgentRun(agent.id, {
        goal: goals[agent.id]?.trim() ? goals[agent.id]?.trim() : undefined,
      });
      setNotice(`Run ${run.id.slice(0, 8)}… started for ${agent.name} (status: ${run.status}).`);
      await load();
    } catch (err) {
      // e.g. 503 when no AI provider is configured — surfaced as-is.
      setActionError(errorMessage(err, 'Failed to start agent run'));
    } finally {
      clearBusy(`run-${agent.id}`);
    }
  };

  const refreshDetail = useCallback(async (runId: string) => {
    const mine = ++detailSeq.current;
    const [fresh, children, delegations, steps] = await Promise.all([
      apiClient.getAgentRun(runId),
      apiClient.getRunChildren(runId),
      apiClient.getRunDelegations(runId),
      apiClient.getRunSteps(runId),
    ]);
    if (detailSeq.current !== mine) return;
    setDetail({ run: fresh, children, delegations, steps });
  }, []);

  const showDetail = async (run: AgentRunResponse) => {
    setBusy(`detail-${run.id}`);
    setActionError(null);
    setDetail({ run, children: [], delegations: [], steps: [] });
    try {
      await refreshDetail(run.id);
    } catch (err) {
      setActionError(errorMessage(err, 'Failed to load run detail'));
    } finally {
      clearBusy(`detail-${run.id}`);
    }
  };

  // Poll the open run detail while the run is active.
  const detailRunId = detail?.run.id;
  const detailActive = detail ? ACTIVE_STATUSES.has(detail.run.status) : false;
  useEffect(() => {
    if (!detailRunId || !detailActive) return;
    const interval = setInterval(() => {
      void refreshDetail(detailRunId).catch(() => undefined);
    }, 10_000);
    return () => clearInterval(interval);
  }, [detailRunId, detailActive, refreshDetail]);

  return (
    <>
      <PageHeader
        title="Agents"
        description="Agent definitions and runs for your organization, including delegation trees."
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

      <form onSubmit={(e) => void createAgent(e)} className={`${cardClass} mb-6 space-y-4`}>
        <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-100">Create agent</h2>
        <div className="grid md:grid-cols-2 gap-4">
          <div>
            <label htmlFor="agent-name" className={labelClass}>
              Name
            </label>
            <input
              id="agent-name"
              required
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              className={inputClass}
              placeholder="e.g. SEO researcher"
              maxLength={255}
            />
          </div>
          <div>
            <label htmlFor="agent-purpose" className={labelClass}>
              Purpose (optional)
            </label>
            <input
              id="agent-purpose"
              value={newPurpose}
              onChange={(e) => setNewPurpose(e.target.value)}
              className={inputClass}
              placeholder="e.g. Finds SEO opportunities"
              maxLength={5000}
            />
          </div>
        </div>
        <button type="submit" disabled={busy === 'create'} className={primaryButtonClass}>
          {busy === 'create' ? 'Creating…' : 'Create agent'}
        </button>
      </form>

      {agents === null && !error && <LoadingState label="Loading agents…" />}
      {error && agents === null && (
        <ErrorState
          title="Failed to load agents"
          message={error}
          retryLabel="Retry loading agents"
          onRetry={() => void load()}
        />
      )}
      {error && agents !== null && (
        <p role="alert" className="mb-4 text-sm text-red-700 dark:text-red-300">
          Could not refresh agents (showing last known list): {error}
        </p>
      )}
      {agents?.length === 0 && (
        <EmptyState
          title="No agents yet"
          hint="Create your first agent above, then start a run with a goal."
        />
      )}
      {agents !== null && agents.length > 0 && (
        <ul className="space-y-4 mb-8" aria-label="Agents">
          {agents.map((agent) => (
            <li key={agent.id} className={cardClass}>
              <div className="flex flex-wrap items-baseline gap-2">
                <h3 className="font-semibold text-slate-900 dark:text-slate-100">{agent.name}</h3>
                <span className="text-xs text-slate-600 dark:text-slate-400">
                  v{agent.version} · max {agent.max_steps} steps ·{' '}
                  {agent.can_delegate ? 'can delegate' : 'no delegation'}
                </span>
              </div>
              {agent.purpose && (
                <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">{agent.purpose}</p>
              )}
              <div className="mt-3 flex flex-col sm:flex-row gap-2">
                <label htmlFor={`goal-${agent.id}`} className="sr-only">
                  Goal for {agent.name}
                </label>
                <input
                  id={`goal-${agent.id}`}
                  value={goals[agent.id] ?? ''}
                  onChange={(e) => setGoals((g) => ({ ...g, [agent.id]: e.target.value }))}
                  className={inputClass}
                  placeholder="e.g. Audit our homepage"
                  maxLength={20000}
                />
                <button
                  type="button"
                  disabled={busy === `run-${agent.id}`}
                  onClick={() => void startRun(agent)}
                  aria-label={`Run agent ${agent.name}`}
                  className={`${primaryButtonClass} shrink-0`}
                >
                  {busy === `run-${agent.id}` ? 'Starting…' : 'Run agent'}
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}

      {(agents?.length ?? 0) >= AGENTS_LIMIT && (
        <p className="mb-4 text-xs text-slate-600 dark:text-slate-400">
          Showing the {AGENTS_LIMIT} most recent agents.
        </p>
      )}
      <h2 className="text-xl font-semibold text-slate-900 dark:text-slate-100 mb-3">
        Runs &amp; delegation tree
      </h2>
      {runs.length >= RUNS_LIMIT && (
        <p className="mb-3 text-xs text-slate-600 dark:text-slate-400">
          Showing the {RUNS_LIMIT} most recent runs.
        </p>
      )}
      {agents !== null && runs.length === 0 && (
        <EmptyState title="No agent runs yet" hint="Runs you start will appear here." />
      )}
      {runs.length > 0 && (
        <div className={`${cardClass} mb-6 overflow-x-auto`}>
          <DelegationTree runs={runs} />
          <ul className="mt-4 space-y-1" aria-label="Run details">
            {runs.map((run) => (
              <li key={run.id} className="flex flex-wrap items-center gap-2 text-sm">
                <span className="font-mono text-xs text-slate-600 dark:text-slate-400">
                  {run.id.slice(0, 8)}…
                </span>
                <span className="text-slate-700 dark:text-slate-200">
                  {run.goal ?? 'Agent run'} — {run.status}
                </span>
                <button
                  type="button"
                  disabled={busy === `detail-${run.id}`}
                  onClick={() => void showDetail(run)}
                  aria-label={`Details for run ${run.id.slice(0, 8)} (${run.goal ?? 'agent run'})`}
                  className={secondaryButtonClass}
                >
                  Details
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      {detail && (
        <section aria-label="Run detail" className={cardClass}>
          <h3 className="font-semibold text-slate-900 dark:text-slate-100">
            Run {detail.run.id.slice(0, 8)}… — {detail.run.status}
          </h3>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
            Started {formatDate(detail.run.started_at)} · {detail.run.tokens_used} tokens ·{' '}
            {detail.run.tool_calls_made} tool calls
            {detailActive ? ' · refreshing automatically…' : ''}
          </p>
          <button
            type="button"
            onClick={() =>
              void refreshDetail(detail.run.id).catch((err) =>
                setActionError(errorMessage(err, 'Failed to refresh run detail'))
              )
            }
            aria-label={`Refresh run ${detail.run.id.slice(0, 8)} detail`}
            className={`${secondaryButtonClass} mt-3`}
          >
            Refresh detail
          </button>
          {detail.run.error && (
            <p className="mt-1 text-sm text-red-600 dark:text-red-400">
              This run hit a problem and could not finish.
            </p>
          )}
          <h4 className="mt-4 font-medium text-slate-900 dark:text-slate-100">
            Delegations ({detail.delegations.length})
          </h4>
          {detail.delegations.length === 0 ? (
            <p className="text-sm text-slate-600 dark:text-slate-400">
              This run delegated to no child agents.
            </p>
          ) : (
            <ul className="text-sm text-slate-700 dark:text-slate-200 space-y-1">
              {detail.delegations.map((d) => (
                <li key={d.id}>
                  → child run {d.child_run_id.slice(0, 8)}… — {d.status}
                  {d.goal ? `: ${d.goal}` : ''}
                </li>
              ))}
            </ul>
          )}
          <h4 className="mt-4 font-medium text-slate-900 dark:text-slate-100">
            Child runs ({detail.children.length})
          </h4>
          {detail.children.length > 0 && <DelegationTree runs={detail.children} />}
          <h4 className="mt-4 font-medium text-slate-900 dark:text-slate-100">
            Steps ({detail.steps.length})
          </h4>
          {detail.steps.length === 0 ? (
            <p className="text-sm text-slate-600 dark:text-slate-400">No steps recorded.</p>
          ) : (
            <ol className="text-sm text-slate-700 dark:text-slate-200 space-y-1 list-decimal ml-5">
              {detail.steps.map((step) => (
                <li key={step.id}>
                  {step.action}
                  {step.duration_ms != null ? ` (${step.duration_ms} ms)` : ''}
                </li>
              ))}
            </ol>
          )}
        </section>
      )}
    </>
  );
}
