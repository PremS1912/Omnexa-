import { render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { apiClient } from '@/lib/api-client';

import HomePage from './page';

// The home route is now the protected Dashboard inside the app shell;
// unauthenticated redirect behaviour is covered in AppShell.test.tsx.
vi.mock('@/components/AppShell', () => ({
  AppShell: ({ children }: { children: React.ReactNode }) => (
    <div data-testid="app-shell">{children}</div>
  ),
}));

vi.mock('@/components/HealthStatus', () => ({
  HealthStatus: () => <div data-testid="health-status">Health Status Component</div>,
}));

vi.mock('@/components/JobsList', () => ({
  JobsList: () => <div data-testid="jobs-list">Jobs List Component</div>,
}));

vi.mock('@/components/AgentRuns', () => ({
  AgentRuns: () => <div data-testid="agent-runs">Agent Runs Component</div>,
}));

// SelfHealingStatus fetches via apiClient.getSelfHealingStatus/isAbortError,
// which this file's api-client mock does not provide; unmocked it threw
// unhandled rejections and failed CI. Its own behaviour is covered in
// SelfHealingStatus.test.tsx.
vi.mock('@/components/SelfHealingStatus', () => ({
  SelfHealingStatus: () => <div data-testid="self-healing-status">Self-Healing Status</div>,
}));

vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace: vi.fn() }),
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

const mockApiClient = vi.mocked(apiClient);

describe('Dashboard home page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockApiClient.getJobs.mockResolvedValue({ items: [], has_more: false });
    mockApiClient.getAgentRuns.mockResolvedValue([]);
    mockApiClient.listFiles.mockResolvedValue([]);
    mockApiClient.listMemory.mockResolvedValue({ items: [], total: 0, limit: 1, offset: 0 });
    mockApiClient.listConversations.mockResolvedValue({ items: [], has_more: false });
  });

  it('renders inside the app shell with health, jobs and agent runs', async () => {
    render(<HomePage />);
    expect(screen.getByTestId('app-shell')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: /dashboard/i })).toBeInTheDocument();
    expect(screen.getByTestId('health-status')).toBeInTheDocument();
    expect(screen.getByTestId('jobs-list')).toBeInTheDocument();
    expect(screen.getByTestId('agent-runs')).toBeInTheDocument();
    await waitFor(() => expect(mockApiClient.listMemory).toHaveBeenCalled());
  });

  it('shows real summary counts from the API', async () => {
    mockApiClient.listFiles.mockResolvedValue([{ id: 'f1' }, { id: 'f2' }] as never);
    mockApiClient.listMemory.mockResolvedValue({ items: [], total: 7, limit: 1, offset: 0 });
    render(<HomePage />);
    await waitFor(() => {
      expect(screen.getByText('7')).toBeInTheDocument();
      expect(screen.getByText('2')).toBeInTheDocument();
    });
    expect(screen.getByText('Memory records')).toBeInTheDocument();
  });

  it('marks a failed summary endpoint unavailable instead of inventing a count', async () => {
    mockApiClient.listFiles.mockRejectedValue(new Error('boom'));
    render(<HomePage />);
    await waitFor(() => expect(screen.getByText('Unavailable')).toBeInTheDocument());
  });

  it('links summary cards to their sections', async () => {
    render(<HomePage />);
    expect(screen.getByRole('link', { name: /agent runs/i })).toHaveAttribute('href', '/agents');
    expect(screen.getByRole('link', { name: /conversations/i })).toHaveAttribute('href', '/chat');
    await waitFor(() => expect(mockApiClient.getJobs).toHaveBeenCalled());
  });
});
