import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { AgentDefinitionResponse, AgentRunResponse } from '@omnexa/contracts';

import { apiClient } from '@/lib/api-client';

import { AgentsPanel } from './AgentsPanel';

vi.mock('@/lib/api-client', () => ({
  apiClient: {
    listAgents: vi.fn(),
    getAgentRuns: vi.fn(),
    getAgentRun: vi.fn(),
    createAgent: vi.fn(),
    startAgentRun: vi.fn(),
    getRunChildren: vi.fn(),
    getRunDelegations: vi.fn(),
    getRunSteps: vi.fn(),
  },
}));

const mockApi = vi.mocked(apiClient);
const now = '2026-12-19T00:00:00Z';

const agent: AgentDefinitionResponse = {
  id: 'agent-1',
  organization_id: 'org-1',
  name: 'Researcher',
  purpose: 'Find things',
  allowed_tools: [],
  can_delegate: true,
  max_steps: 10,
  max_wall_clock_seconds: 300,
  max_tokens: 16000,
  max_tool_calls: 20,
  max_cost: 10,
  version: 1,
  created_at: now,
  updated_at: now,
};

const run: AgentRunResponse = {
  id: 'run-12345678',
  organization_id: 'org-1',
  agent_definition_id: 'agent-1',
  status: 'completed',
  goal: 'Grow signups',
  depth: 0,
  current_step: 2,
  total_steps: 2,
  tokens_used: 42,
  tool_calls_made: 1,
  cost_estimate: 0.01,
  created_at: now,
  updated_at: now,
};

describe('AgentsPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockApi.listAgents.mockResolvedValue([agent]);
    mockApi.getAgentRuns.mockResolvedValue([run]);
    mockApi.getAgentRun.mockResolvedValue(run);
  });

  it('lists agents and runs with the delegation tree', async () => {
    render(<AgentsPanel />);
    await waitFor(() => expect(screen.getByText('Researcher')).toBeInTheDocument());
    expect(screen.getByLabelText('Agent delegation tree')).toBeInTheDocument();
    expect(screen.getAllByText(/Grow signups/).length).toBeGreaterThan(0);
  });

  it('shows an honest empty state when there are no agents or runs', async () => {
    mockApi.listAgents.mockResolvedValue([]);
    mockApi.getAgentRuns.mockResolvedValue([]);
    render(<AgentsPanel />);
    await waitFor(() => expect(screen.getByText('No agents yet')).toBeInTheDocument());
    expect(screen.getByText('No agent runs yet')).toBeInTheDocument();
  });

  it('creates an agent and starts a run with a goal', async () => {
    mockApi.createAgent.mockResolvedValue({ ...agent, id: 'agent-2', name: 'Writer' });
    mockApi.startAgentRun.mockResolvedValue({ ...run, id: 'run-87654321', status: 'queued' });
    render(<AgentsPanel />);
    await waitFor(() => expect(screen.getByText('Researcher')).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Writer' } });
    fireEvent.click(screen.getByRole('button', { name: 'Create agent' }));
    await waitFor(() =>
      expect(mockApi.createAgent).toHaveBeenCalledWith({ name: 'Writer', purpose: undefined })
    );

    fireEvent.change(screen.getByLabelText('Goal for Researcher'), {
      target: { value: 'Audit SEO' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Run agent Researcher' }));
    await waitFor(() =>
      expect(mockApi.startAgentRun).toHaveBeenCalledWith('agent-1', { goal: 'Audit SEO' })
    );
  });

  it('surfaces run failures (e.g. no provider) instead of hiding them', async () => {
    mockApi.startAgentRun.mockRejectedValue(new Error('No AI provider is configured.'));
    render(<AgentsPanel />);
    await waitFor(() => expect(screen.getByText('Researcher')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: 'Run agent Researcher' }));
    await waitFor(() =>
      expect(screen.getByText(/No AI provider is configured/)).toBeInTheDocument()
    );
  });

  it('loads delegations, children and steps for a run', async () => {
    mockApi.getRunChildren.mockResolvedValue([]);
    mockApi.getRunDelegations.mockResolvedValue([]);
    mockApi.getRunSteps.mockResolvedValue([
      {
        id: 'step-1',
        agent_run_id: run.id,
        step_index: 0,
        action: 'llm_call',
        duration_ms: 120,
        created_at: now,
      },
    ]);
    render(<AgentsPanel />);
    await waitFor(() => expect(screen.getByText('Researcher')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /Details for run run-1234/ }));
    await waitFor(() => expect(screen.getByText(/llm_call/)).toBeInTheDocument());
    expect(screen.getByText(/delegated to no child agents/)).toBeInTheDocument();
  });
});
