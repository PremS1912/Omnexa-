import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { apiClient } from '@/lib/api-client';

import { ResetPasswordPanel } from './ResetPasswordPanel';

let search = 'token=abc123tokenvalue';
vi.mock('next/navigation', () => ({
  useSearchParams: () => new URLSearchParams(search),
}));

vi.mock('@/lib/api-client', () => ({
  apiClient: { resetPassword: vi.fn() },
}));

const mockApiClient = vi.mocked(apiClient);

describe('ResetPasswordPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    search = 'token=abc123tokenvalue';
  });

  it('resets the password and links back to sign in', async () => {
    mockApiClient.resetPassword.mockResolvedValueOnce({ message: 'Password updated.' });
    render(<ResetPasswordPanel />);
    fireEvent.change(screen.getByLabelText(/^new password$/i), {
      target: { value: 'brandnewpass1' },
    });
    fireEvent.change(screen.getByLabelText(/confirm new password/i), {
      target: { value: 'brandnewpass1' },
    });
    fireEvent.click(screen.getByRole('button', { name: /set new password/i }));
    await waitFor(() => expect(screen.getByRole('status')).toBeInTheDocument());
    expect(mockApiClient.resetPassword).toHaveBeenCalledWith('abc123tokenvalue', 'brandnewpass1');
    expect(screen.getByRole('link', { name: /go to sign in/i })).toBeInTheDocument();
  });

  it('shows a clear error for an invalid/expired link', async () => {
    mockApiClient.resetPassword.mockRejectedValueOnce(
      new Error('This reset link is invalid or has expired. Request a new one.')
    );
    render(<ResetPasswordPanel />);
    fireEvent.change(screen.getByLabelText(/^new password$/i), {
      target: { value: 'brandnewpass1' },
    });
    fireEvent.change(screen.getByLabelText(/confirm new password/i), {
      target: { value: 'brandnewpass1' },
    });
    fireEvent.click(screen.getByRole('button', { name: /set new password/i }));
    await waitFor(() => expect(screen.getByRole('alert')).toBeInTheDocument());
    expect(screen.getByRole('alert')).toHaveTextContent(/invalid or has expired/i);
  });

  it('rejects mismatched passwords without calling the API', async () => {
    render(<ResetPasswordPanel />);
    fireEvent.change(screen.getByLabelText(/^new password$/i), {
      target: { value: 'brandnewpass1' },
    });
    fireEvent.change(screen.getByLabelText(/confirm new password/i), {
      target: { value: 'differentpass1' },
    });
    fireEvent.click(screen.getByRole('button', { name: /set new password/i }));
    await waitFor(() => expect(screen.getByRole('alert')).toBeInTheDocument());
    expect(mockApiClient.resetPassword).not.toHaveBeenCalled();
  });

  it('shows an error state when the token is missing', () => {
    search = '';
    render(<ResetPasswordPanel />);
    expect(screen.getByRole('alert')).toHaveTextContent(/missing its token/i);
  });
});
