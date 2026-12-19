import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import type { AgentRunResponse } from '@omnexa/contracts';

import { buildRunTree, DelegationTree } from '@/components/DelegationTree';

function makeRun(overrides: Partial<AgentRunResponse>): AgentRunResponse {
  return {
    id: 'run-1',
    organization_id: 'org-1',
    agent_definition_id: 'agent-1',
    status: 'completed',
    goal: 'Parent goal',
    depth: 0,
    parent_run_id: null,
    root_run_id: null,
    current_step: 1,
    total_steps: 1,
    tokens_used: 10,
    tool_calls_made: 1,
    cost_estimate: 0,
    created_at: '2026-12-19T00:00:00Z',
    updated_at: '2026-12-19T00:01:00Z',
    ...overrides,
  };
}

describe('DelegationTree', () => {
  it('renders parent and nested child runs', () => {
    const runs = [
      makeRun({ id: 'parent-1234', goal: 'Research competitors' }),
      makeRun({
        id: 'child-5678',
        goal: 'Summarise pricing',
        depth: 1,
        parent_run_id: 'parent-1234',
        status: 'running',
      }),
    ];
    render(<DelegationTree runs={runs} />);
    expect(screen.getByText('Research competitors')).toBeInTheDocument();
    expect(screen.getByText('Summarise pricing')).toBeInTheDocument();
    expect(screen.getByText('running')).toBeInTheDocument();
    expect(screen.getByText(/depth 1/)).toBeInTheDocument();
  });

  it('shows empty state', () => {
    render(<DelegationTree runs={[]} />);
    expect(screen.getByText(/no agent runs/i)).toBeInTheDocument();
  });

  it('treats orphaned children as roots', () => {
    const tree = buildRunTree([makeRun({ id: 'orphan-1', parent_run_id: 'missing-parent' })]);
    expect(tree).toHaveLength(1);
    expect(tree[0]?.run.id).toBe('orphan-1');
  });

  it('does not drop runs in a parent cycle', () => {
    const runs = [
      makeRun({ id: 'a-1', goal: 'Run A', parent_run_id: 'b-1' }),
      makeRun({ id: 'b-1', goal: 'Run B', parent_run_id: 'a-1' }),
    ];
    render(<DelegationTree runs={runs} />);
    expect(screen.getByText('Run A')).toBeInTheDocument();
    expect(screen.getByText('Run B')).toBeInTheDocument();
    expect(screen.getByText(/parent cycle detected/)).toBeInTheDocument();
  });

  it('handles a self-parent run', () => {
    const tree = buildRunTree([makeRun({ id: 'self-1', parent_run_id: 'self-1' })]);
    expect(tree).toHaveLength(1);
    expect(tree[0]?.cycleCut).toBe(true);
  });
});
