import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { apiClient } from '@/lib/api-client';

import { DashboardPanel } from './DashboardPanel';

vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace: vi.fn() }),
}));

vi.mock('@/components/HealthStatus', () => ({
  HealthStatus: () => <div data-testid="health-status" />,
}));
vi.mock('@/components/SelfHealingStatus', () => ({
  SelfHealingStatus: () => <div data-testid="self-healing-status" />,
}));
vi.mock('@/components/JobsList', () => ({
  JobsList: () => <div data-testid="jobs-list" />,
}));
vi.mock('@/components/AgentRuns', () => ({
  AgentRuns: () => <div data-testid="agent-runs" />,
}));

vi.mock('@/lib/api-client', () => ({
  apiClient: {
    getJobs: vi.fn(),
    getAgentRuns: vi.fn(),
    listFiles: vi.fn(),
    listMemory: vi.fn(),
    listConversations: vi.fn(),
  },
}));

const mockApi = vi.mocked(apiClient);

describe('DashboardPanel summary counts', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockApi.getJobs.mockResolvedValue({ items: [], has_more: false });
    mockApi.getAgentRuns.mockResolvedValue([]);
    mockApi.listFiles.mockResolvedValue([]);
    mockApi.listMemory.mockResolvedValue({ items: [], total: 0, limit: 1, offset: 0 });
    mockApi.listConversations.mockResolvedValue({ items: [], has_more: false });
  });

  it('labels page counts as recent and marks full pages with +', async () => {
    mockApi.getJobs.mockResolvedValue({
      items: Array.from({ length: 20 }, (_, i) => ({ id: `j${i}` })) as never,
      has_more: true,
    });
    mockApi.listMemory.mockResolvedValue({ items: [], total: 42, limit: 1, offset: 0 });
    render(<DashboardPanel />);
    await waitFor(() => expect(screen.getByText('20+')).toBeInTheDocument());
    expect(screen.getByText('Jobs (recent)')).toBeInTheDocument();
    expect(screen.getByText('Agent runs (recent)')).toBeInTheDocument();
    // Memory is a real total, unlabelled as recent.
    expect(screen.getByText('42')).toBeInTheDocument();
    expect(screen.getByText('Memory records')).toBeInTheDocument();
    // Self-healing status is mounted on the dashboard next to health.
    expect(screen.getByTestId('health-status')).toBeInTheDocument();
    expect(screen.getByTestId('self-healing-status')).toBeInTheDocument();
  });

  it('offers a retry when a summary endpoint is unavailable', async () => {
    mockApi.listFiles.mockRejectedValueOnce(new Error('down'));
    render(<DashboardPanel />);
    const retry = await screen.findByRole('button', { name: 'Retry summary counts' });
    mockApi.listFiles.mockResolvedValue([{ id: 'f1' }] as never);
    fireEvent.click(retry);
    await waitFor(() => expect(screen.getByText('1')).toBeInTheDocument());
    expect(screen.queryByText('Unavailable')).not.toBeInTheDocument();
  });
});
