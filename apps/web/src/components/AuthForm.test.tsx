import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiError, apiClient } from '@/lib/api-client';

import { AuthForm } from './AuthForm';

vi.mock('@/lib/api-client', () => ({
  apiClient: {
    login: vi.fn(),
    register: vi.fn(),
    forgotPassword: vi.fn(),
    resetPassword: vi.fn(),
  },
  ApiError: class extends Error {
    constructor(
      message: string,
      public status: number,
      public code?: string
    ) {
      super(message);
      this.name = 'ApiError';
    }
  },
}));

const mockApiClient = vi.mocked(apiClient);

describe('AuthForm', () => {
  const onSuccess = vi.fn();

  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders login form by default', () => {
    render(<AuthForm onSuccess={onSuccess} />);

    expect(screen.getByRole('heading', { name: /sign in to omnexa/i })).toBeInTheDocument();
    expect(screen.getByLabelText(/email address/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/password/i)).toBeInTheDocument();
    expect(screen.queryByLabelText(/first name/i)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^sign in$/i })).toBeInTheDocument();
  });

  it('allows switching between Login and Register', () => {
    render(<AuthForm onSuccess={onSuccess} />);

    fireEvent.click(screen.getByRole('button', { name: /sign up/i }));

    expect(screen.getByRole('heading', { name: /create an account/i })).toBeInTheDocument();
    expect(screen.getByLabelText(/first name/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/last name/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^create account$/i })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /^sign in$/i }));

    expect(screen.getByRole('heading', { name: /sign in to omnexa/i })).toBeInTheDocument();
  });

  it('submits login request and calls onSuccess', async () => {
    mockApiClient.login.mockResolvedValueOnce({
      access_token: 'tok',
      refresh_token: 'ref',
      token_type: 'Bearer',
      expires_in: 3600,
    });

    render(<AuthForm onSuccess={onSuccess} />);

    fireEvent.change(screen.getByLabelText(/email address/i), {
      target: { value: 'user@example.com' },
    });
    fireEvent.change(screen.getByLabelText(/password/i), {
      target: { value: 'password123' },
    });

    fireEvent.click(screen.getByRole('button', { name: /^sign in$/i }));

    await waitFor(() => {
      expect(mockApiClient.login).toHaveBeenCalledTimes(1);
      expect(onSuccess).toHaveBeenCalledTimes(1);
    });
  });

  it('submits registration request and calls onSuccess', async () => {
    mockApiClient.register.mockResolvedValueOnce({
      user: { id: '1', email: 'user@example.com' },
      organization: { id: 'org1', name: 'Org', slug: 'user' },
      tokens: {
        access_token: 'tok',
        refresh_token: 'ref',
        token_type: 'Bearer',
        expires_in: 3600,
      },
    });

    render(<AuthForm onSuccess={onSuccess} />);

    fireEvent.click(screen.getByRole('button', { name: /sign up/i }));

    fireEvent.change(screen.getByLabelText(/first name/i), {
      target: { value: 'John' },
    });
    fireEvent.change(screen.getByLabelText(/last name/i), {
      target: { value: 'Doe' },
    });
    fireEvent.change(screen.getByLabelText(/email address/i), {
      target: { value: 'user@example.com' },
    });
    fireEvent.change(screen.getByLabelText(/password/i), {
      target: { value: 'password123' },
    });

    fireEvent.click(screen.getByRole('button', { name: /^create account$/i }));

    await waitFor(() => {
      expect(mockApiClient.register).toHaveBeenCalledTimes(1);
      expect(onSuccess).toHaveBeenCalledTimes(1);
    });
  });

  it('displays API error message on failure', async () => {
    mockApiClient.login.mockRejectedValueOnce(new ApiError('Invalid email or password', 401));

    render(<AuthForm onSuccess={onSuccess} />);

    fireEvent.change(screen.getByLabelText(/email address/i), {
      target: { value: 'user@example.com' },
    });
    fireEvent.change(screen.getByLabelText(/password/i), {
      target: { value: 'wrongpassword' },
    });

    fireEvent.click(screen.getByRole('button', { name: /^sign in$/i }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Invalid email or password');
    });
    expect(onSuccess).not.toHaveBeenCalled();
  });

  it('does not enforce minLength on login (legacy passwords) but does on register', () => {
    render(<AuthForm onSuccess={onSuccess} />);
    expect(screen.getByLabelText(/password/i)).not.toHaveAttribute('minlength');
    fireEvent.click(screen.getByRole('button', { name: /sign up/i }));
    expect(screen.getByLabelText(/password/i)).toHaveAttribute('minlength', '8');
    expect(screen.getByLabelText(/password/i)).toHaveAttribute('aria-describedby', 'password-hint');
  });

  it('sends a password reset link and shows the generic response', async () => {
    mockApiClient.forgotPassword.mockResolvedValueOnce({
      message: 'If an account exists for that email, a password reset link has been sent.',
    });
    render(<AuthForm onSuccess={onSuccess} />);
    fireEvent.change(screen.getByLabelText(/email address/i), {
      target: { value: 'user@example.com' },
    });
    fireEvent.click(screen.getByRole('button', { name: /forgot your password/i }));
    fireEvent.click(screen.getByRole('button', { name: /send reset link/i }));
    await waitFor(() => {
      expect(screen.getByRole('status')).toHaveTextContent(/if an account exists/i);
    });
    expect(mockApiClient.forgotPassword).toHaveBeenCalledWith('user@example.com');
  });

  it('links the form error to the inputs with aria-describedby', async () => {
    mockApiClient.login.mockRejectedValueOnce(new ApiError('Invalid email or password', 401));
    render(<AuthForm onSuccess={onSuccess} />);
    fireEvent.change(screen.getByLabelText(/email address/i), {
      target: { value: '  user@example.com  ' },
    });
    fireEvent.change(screen.getByLabelText(/password/i), { target: { value: 'wrong' } });
    fireEvent.click(screen.getByRole('button', { name: /^sign in$/i }));
    await waitFor(() => expect(screen.getByRole('alert')).toBeInTheDocument());
    expect(screen.getByLabelText(/email address/i)).toHaveAttribute(
      'aria-describedby',
      'auth-form-error'
    );
    expect(screen.getByLabelText(/password/i)).toHaveAttribute('aria-invalid', 'true');
    // Email is trimmed before sending.
    expect(mockApiClient.login).toHaveBeenCalledWith({
      email: 'user@example.com',
      password: 'wrong',
    });
  });
});
