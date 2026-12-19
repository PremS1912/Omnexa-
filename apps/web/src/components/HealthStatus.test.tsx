import { render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { HealthResponse, ReadinessResponse } from '@omnexa/contracts';

import { HealthStatus } from '@/components/HealthStatus';
import { apiClient } from '@/lib/api-client';

vi.mock('@/lib/api-client', () => ({
  isAbortError: (err: unknown) => err instanceof Error && err.name === 'AbortError',
  apiClient: { getHealth: vi.fn(), getReadiness: vi.fn() },
}));

const mockApiClient = vi.mocked(apiClient);

describe('HealthStatus', () => {
  const mockHealth: HealthResponse = {
    status: 'healthy',
    timestamp: '2024-01-15T10:30:00Z',
    version: '0.1.0',
  };

  const mockReadiness: ReadinessResponse = {
    status: 'ready',
    timestamp: '2024-01-15T10:30:00Z',
    checks: [
      { name: 'database', status: 'pass', detail: 'Connected' },
      { name: 'redis', status: 'pass', detail: 'Connected' },
    ],
  };

  beforeEach(() => {
    vi.clearAllMocks();
    mockApiClient.getHealth.mockResolvedValue(mockHealth);
    mockApiClient.getReadiness.mockResolvedValue(mockReadiness);
  });

  it('renders loading state initially', () => {
    mockApiClient.getHealth.mockImplementation(() => new Promise<never>(() => undefined));
    mockApiClient.getReadiness.mockImplementation(() => new Promise<never>(() => undefined));

    render(<HealthStatus />);

    expect(screen.getByText(/liveness/i)).toBeInTheDocument();
    expect(screen.getByText(/readiness/i)).toBeInTheDocument();
  });

  it('displays health status when loaded', async () => {
    render(<HealthStatus />);

    await waitFor(() => {
      expect(screen.getByText('healthy')).toBeInTheDocument();
    });

    expect(screen.getByText('0.1.0')).toBeInTheDocument();
  });

  it('displays readiness status when loaded', async () => {
    render(<HealthStatus />);

    await waitFor(() => {
      expect(screen.getByText('ready')).toBeInTheDocument();
    });

    expect(screen.getByText('database')).toBeInTheDocument();
    expect(screen.getByText('redis')).toBeInTheDocument();
  });

  it('displays error state on failure', async () => {
    mockApiClient.getHealth.mockRejectedValue(new Error('Network error'));
    mockApiClient.getReadiness.mockRejectedValue(new Error('Network error'));

    render(<HealthStatus />);

    await waitFor(() => {
      expect(screen.getByText(/failed to load health status/i)).toBeInTheDocument();
    });

    expect(screen.getByRole('button', { name: /retry/i })).toBeInTheDocument();
  });

  it('shows degraded status with correct styling', async () => {
    mockApiClient.getHealth.mockResolvedValue({ ...mockHealth, status: 'degraded' });
    mockApiClient.getReadiness.mockResolvedValue({ ...mockReadiness, status: 'not_ready' });

    render(<HealthStatus />);

    await waitFor(() => {
      expect(screen.getByText('degraded')).toBeInTheDocument();
      expect(screen.getByText('not_ready')).toBeInTheDocument();
    });
  });

  it('keeps last good data when a refresh fails instead of blanking', async () => {
    vi.useFakeTimers();
    try {
      render(<HealthStatus />);
      await vi.waitFor(() => expect(screen.getByText('healthy')).toBeInTheDocument());
      mockApiClient.getHealth.mockRejectedValue(new Error('boom'));
      mockApiClient.getReadiness.mockRejectedValue(new Error('boom'));
      await vi.advanceTimersByTimeAsync(30_000);
      await vi.waitFor(() =>
        expect(screen.getByText(/showing last known status/)).toBeInTheDocument()
      );
      // Good data is still on screen, no skeleton flash.
      expect(screen.getByText('healthy')).toBeInTheDocument();
      expect(screen.getByText('ready')).toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Retry health status' })).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });
});
