import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { apiClient } from '@/lib/api-client';

import HomePage from './page';

vi.mock('@/components/HealthStatus', () => ({
  HealthStatus: () => <div data-testid="health-status">Health Status Component</div>,
}));

vi.mock('@/components/JobsList', () => ({
  JobsList: ({ onUnauthorized }: { onUnauthorized?: () => void }) => (
    <div data-testid="jobs-list">
      Jobs List Component
      <button onClick={onUnauthorized} data-testid="trigger-unauthorized">
        Trigger 401
      </button>
    </div>
  ),
}));

vi.mock('@/components/AgentRuns', () => ({
  AgentRuns: () => <div data-testid="agent-runs">Agent Runs Component</div>,
}));

vi.mock('@/lib/api-client', () => ({
  apiClient: {
    getStoredAccessToken: vi.fn(),
    getMe: vi.fn(),
    logout: vi.fn(),
  },
}));

const mockApiClient = vi.mocked(apiClient);

describe('HomePage Authentication integration', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders unauthenticated state and does not show JobsList when no token exists', async () => {
    mockApiClient.getStoredAccessToken.mockReturnValue(null);

    render(<HomePage />);

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /sign in to omnexa/i })).toBeInTheDocument();
    });

    expect(screen.getByTestId('health-status')).toBeInTheDocument();
    expect(screen.queryByTestId('jobs-list')).not.toBeInTheDocument();
  });

  it('renders authenticated dashboard with JobsList and logout button when token exists', async () => {
    mockApiClient.getStoredAccessToken.mockReturnValue('valid-token');
    mockApiClient.getMe.mockResolvedValue({
      id: 'user-id',
      email: 'alex@example.com',
      organizations: [],
    });

    render(<HomePage />);

    await waitFor(() => {
      expect(screen.getByTestId('jobs-list')).toBeInTheDocument();
      expect(screen.getByText('alex@example.com')).toBeInTheDocument();
      expect(screen.getByRole('button', { name: /logout/i })).toBeInTheDocument();
    });

    expect(screen.getByTestId('health-status')).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: /sign in to omnexa/i })).not.toBeInTheDocument();
  });

  it('transitions back to unauthenticated when logout is clicked', async () => {
    mockApiClient.getStoredAccessToken.mockReturnValue('valid-token');
    mockApiClient.getMe.mockResolvedValue({
      id: 'user-id',
      email: 'alex@example.com',
      organizations: [],
    });
    mockApiClient.logout.mockResolvedValue(undefined);

    render(<HomePage />);

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /logout/i })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: /logout/i }));

    await waitFor(() => {
      expect(mockApiClient.logout).toHaveBeenCalledTimes(1);
      expect(screen.getByRole('heading', { name: /sign in to omnexa/i })).toBeInTheDocument();
      expect(screen.queryByTestId('jobs-list')).not.toBeInTheDocument();
    });
  });

  it('transitions back to unauthenticated when JobsList triggers onUnauthorized', async () => {
    mockApiClient.getStoredAccessToken.mockReturnValue('valid-token');
    mockApiClient.getMe.mockResolvedValue({
      id: 'user-id',
      email: 'alex@example.com',
      organizations: [],
    });

    render(<HomePage />);

    await waitFor(() => {
      expect(screen.getByTestId('jobs-list')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByTestId('trigger-unauthorized'));

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /sign in to omnexa/i })).toBeInTheDocument();
      expect(screen.queryByTestId('jobs-list')).not.toBeInTheDocument();
    });
  });
});
