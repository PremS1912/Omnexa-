import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { apiClient } from '@/lib/api-client';
import { AuthProvider } from '@/lib/auth-context';

import { AppShell } from './AppShell';

const replace = vi.fn();
let pathname = '/agents';

vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace }),
  usePathname: () => pathname,
}));

vi.mock('@/lib/api-client', () => ({
  ApiError: class ApiError extends Error {
    constructor(
      message: string,
      public status: number
    ) {
      super(message);
    }
  },
  apiClient: {
    getStoredAccessToken: vi.fn(),
    getMe: vi.fn(),
    logout: vi.fn(),
  },
}));

const mockApiClient = vi.mocked(apiClient);

function renderShell() {
  return render(
    <AuthProvider>
      <AppShell>
        <p>Protected content</p>
      </AppShell>
    </AuthProvider>
  );
}

describe('AppShell', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    pathname = '/agents';
  });

  it('redirects to login with next= when there is no token', async () => {
    mockApiClient.getStoredAccessToken.mockReturnValue(null);
    renderShell();
    await waitFor(() => expect(replace).toHaveBeenCalledWith('/login?next=%2Fagents'));
    expect(screen.queryByText('Protected content')).not.toBeInTheDocument();
  });

  it('shows navigation, user email and content when authenticated', async () => {
    mockApiClient.getStoredAccessToken.mockReturnValue('tok');
    mockApiClient.getMe.mockResolvedValue({
      id: 'u1',
      email: 'alex@example.com',
      organizations: [],
    });
    renderShell();
    await waitFor(() => expect(screen.getByText('Protected content')).toBeInTheDocument());
    for (const label of ['Dashboard', 'Agents', 'Files & RAG', 'Memory', 'Chat', 'Settings']) {
      expect(screen.getByRole('link', { name: label })).toBeInTheDocument();
    }
    expect(screen.getByRole('link', { name: 'Agents' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByText('alex@example.com')).toBeInTheDocument();
  });

  it('logs out and returns to login', async () => {
    mockApiClient.getStoredAccessToken.mockReturnValue('tok');
    mockApiClient.getMe.mockResolvedValue({ id: 'u1', email: 'a@b.c', organizations: [] });
    mockApiClient.logout.mockResolvedValue(undefined);
    renderShell();
    await waitFor(() => expect(screen.getByText('Protected content')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /logout/i }));
    await waitFor(() => {
      expect(mockApiClient.logout).toHaveBeenCalledTimes(1);
      expect(replace).toHaveBeenCalledWith('/login');
    });
  });
});
