import { render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { AgentRunResponse } from '@omnexa/contracts';

import { apiClient } from '@/lib/api-client';

import { AgentRuns } from './AgentRuns';

vi.mock('@/lib/api-client', () => ({
  ApiError: class ApiError extends Error {
    constructor(
      message: string,
      public status: number
    ) {
      super(message);
      this.name = 'ApiError';
    }
  },
  isAbortError: (err: unknown) => err instanceof Error && err.name === 'AbortError',
  apiClient: { getAgentRuns: vi.fn() },
}));

const mockApi = vi.mocked(apiClient);
const now = '2026-12-19T00:00:00Z';

function run(id: string, status: string): AgentRunResponse {
  return {
    id,
    organization_id: 'org-1',
    agent_definition_id: 'agent-1',
    status,
    goal: `Goal ${id}`,
    depth: 0,
    parent_run_id: null,
    root_run_id: null,
    current_step: 1,
    total_steps: 1,
    tokens_used: 10,
    tool_calls_made: 1,
    cost_estimate: 0,
    created_at: now,
    updated_at: now,
  };
}

describe('AgentRuns', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders runs and polls while a run is active', async () => {
    vi.useFakeTimers();
    try {
      mockApi.getAgentRuns.mockResolvedValue([run('run-1', 'running')]);
      render(<AgentRuns />);
      await vi.waitFor(() => expect(screen.getByText('Goal run-1')).toBeInTheDocument());
      expect(mockApi.getAgentRuns).toHaveBeenCalledTimes(1);
      await vi.advanceTimersByTimeAsync(15_000);
      expect(mockApi.getAgentRuns).toHaveBeenCalledTimes(2);
    } finally {
      vi.useRealTimers();
    }
  });

  it('shows a retryable error when the first load fails', async () => {
    mockApi.getAgentRuns.mockRejectedValue(new Error('api down'));
    render(<AgentRuns />);
    await waitFor(() =>
      expect(screen.getByText(/Failed to load agent runs: api down/)).toBeInTheDocument()
    );
    expect(screen.getByRole('button', { name: 'Retry loading agent runs' })).toBeInTheDocument();
  });
});
