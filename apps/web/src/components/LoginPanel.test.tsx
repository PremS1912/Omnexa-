import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useAuth } from '@/lib/auth-context';

import { LoginPanel } from './LoginPanel';

const replace = vi.fn();
let search = '';

vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace }),
  useSearchParams: () => new URLSearchParams(search),
}));

vi.mock('@/lib/auth-context', () => ({
  useAuth: vi.fn(),
}));

vi.mock('@/components/AuthForm', () => ({
  AuthForm: ({ onSuccess }: { onSuccess: () => void }) => (
    <button type="button" onClick={onSuccess}>
      fake sign in
    </button>
  ),
}));

vi.mock('@/components/PwaInstall', () => ({
  PwaInstall: () => null,
}));

const mockUseAuth = vi.mocked(useAuth);

describe('LoginPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    search = '';
  });

  it('navigates to a safe next only after the session check confirms', async () => {
    search = 'next=/agents';
    const refresh = vi.fn(() => Promise.resolve({ id: 'u1', email: 'a@b.c' }));
    mockUseAuth.mockReturnValue({
      status: 'anon',
      user: null,
      error: null,
      refresh,
      logout: vi.fn(),
    } as never);
    render(<LoginPanel />);
    fireEvent.click(screen.getByRole('button', { name: 'fake sign in' }));
    await waitFor(() => expect(replace).toHaveBeenCalledWith('/agents'));
    expect(refresh).toHaveBeenCalledTimes(1);
  });

  it('does not navigate when the session check fails after sign-in', async () => {
    const refresh = vi.fn(() => Promise.resolve(null));
    mockUseAuth.mockReturnValue({
      status: 'anon',
      user: null,
      error: null,
      refresh,
      logout: vi.fn(),
    } as never);
    render(<LoginPanel />);
    fireEvent.click(screen.getByRole('button', { name: 'fake sign in' }));
    await waitFor(() =>
      expect(screen.getByText(/session could not be verified/)).toBeInTheDocument()
    );
    expect(replace).not.toHaveBeenCalled();
  });

  it('rejects a backslash open-redirect next', async () => {
    search = 'next=/%5Cevil.example';
    mockUseAuth.mockReturnValue({
      status: 'authed',
      user: { id: 'u1', email: 'a@b.c' },
      error: null,
      refresh: vi.fn(),
      logout: vi.fn(),
    } as never);
    render(<LoginPanel />);
    await waitFor(() => expect(replace).toHaveBeenCalledWith('/'));
  });
});
