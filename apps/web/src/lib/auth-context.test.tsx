import { act, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiError, apiClient } from '@/lib/api-client';

import { AuthProvider, useAuth } from './auth-context';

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
  apiClient: {
    getMe: vi.fn(),
    logout: vi.fn(),
  },
}));

const mockApi = vi.mocked(apiClient);

let refreshFn: (() => Promise<unknown>) | null = null;
let logoutFn: (() => Promise<void>) | null = null;

function Probe() {
  const { status, user, error, refresh, logout } = useAuth();
  refreshFn = refresh;
  logoutFn = logout;
  return (
    <div>
      <span data-testid="status">{status}</span>
      <span data-testid="email">{user?.email ?? ''}</span>
      <span data-testid="error">{error ?? ''}</span>
    </div>
  );
}

function renderProvider() {
  return render(
    <AuthProvider>
      <Probe />
    </AuthProvider>
  );
}

describe('AuthProvider', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    refreshFn = null;
    logoutFn = null;
  });

  it('restores the session on load (cookie refresh happens inside getMe)', async () => {
    mockApi.getMe.mockResolvedValue({ id: 'u1', email: 'a@b.c', organizations: [] });
    renderProvider();
    await waitFor(() => expect(screen.getByTestId('status')).toHaveTextContent('authed'));
    expect(screen.getByTestId('email')).toHaveTextContent('a@b.c');
  });

  it('is anon when the session check 401s', async () => {
    mockApi.getMe.mockRejectedValue(new ApiError('unauthorized', 401));
    renderProvider();
    await waitFor(() => expect(screen.getByTestId('status')).toHaveTextContent('anon'));
    expect(screen.getByTestId('error')).toHaveTextContent('');
  });

  it('retries transient failures (cold start) then is error, not anon', async () => {
    vi.useFakeTimers();
    try {
      mockApi.getMe.mockRejectedValue(new ApiError('Could not reach the API', 0));
      renderProvider();
      await act(async () => {
        await vi.advanceTimersByTimeAsync(70_000);
      });
      expect(screen.getByTestId('status')).toHaveTextContent('error');
      expect(screen.getByTestId('error')).toHaveTextContent('Could not reach the API');
      expect(mockApi.getMe.mock.calls.length).toBeGreaterThan(1);
    } finally {
      vi.useRealTimers();
    }
  });

  it('retries a plain 500 (proxy/API mid-redeploy) and recovers', async () => {
    vi.useFakeTimers();
    try {
      mockApi.getMe
        .mockRejectedValueOnce(new ApiError('temporarily unavailable', 500))
        .mockRejectedValueOnce(new ApiError('temporarily unavailable', 502))
        .mockResolvedValue({ id: 'u1', email: 'a@b.c', organizations: [] });
      renderProvider();
      await act(async () => {
        await vi.advanceTimersByTimeAsync(10_000);
      });
      expect(screen.getByTestId('status')).toHaveTextContent('authed');
      expect(screen.getByTestId('email')).toHaveTextContent('a@b.c');
    } finally {
      vi.useRealTimers();
    }
  });

  it('latest refresh wins over a slow stale response', async () => {
    let resolveSlow: ((v: { id: string; email: string }) => void) | null = null;
    mockApi.getMe
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            resolveSlow = resolve;
          })
      )
      .mockResolvedValueOnce({ id: 'u2', email: 'new@b.c', organizations: [] });

    renderProvider();
    await act(async () => {
      await refreshFn?.();
    });
    expect(screen.getByTestId('email')).toHaveTextContent('new@b.c');

    // The stale first response arrives late and must not overwrite.
    act(() => {
      resolveSlow?.({ id: 'u1', email: 'old@b.c' });
    });
    expect(screen.getByTestId('email')).toHaveTextContent('new@b.c');
    expect(screen.getByTestId('status')).toHaveTextContent('authed');
  });

  it('logout clears the session state', async () => {
    mockApi.getMe.mockResolvedValue({ id: 'u1', email: 'a@b.c', organizations: [] });
    mockApi.logout.mockResolvedValue(undefined);
    renderProvider();
    await waitFor(() => expect(screen.getByTestId('status')).toHaveTextContent('authed'));
    await act(async () => {
      await logoutFn?.();
    });
    expect(screen.getByTestId('status')).toHaveTextContent('anon');
    expect(screen.getByTestId('email')).toHaveTextContent('');
  });
});
