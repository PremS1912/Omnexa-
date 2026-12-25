'use client';

import { useState } from 'react';

import { inputClass, labelClass, primaryButtonClass } from '@/components/ui';
import { ApiError, apiClient } from '@/lib/api-client';

interface AuthFormProps {
  onSuccess: () => void;
}

export function AuthForm({ onSuccess }: AuthFormProps) {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [firstName, setFirstName] = useState('');
  const [lastName, setLastName] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showForgot, setShowForgot] = useState(false);
  const [forgotSent, setForgotSent] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (loading) return;
    setError(null);
    setLoading(true);

    try {
      if (mode === 'login') {
        await apiClient.login({ email: email.trim(), password });
      } else {
        await apiClient.register({
          email: email.trim(),
          password,
          first_name: firstName.trim() || undefined,
          last_name: lastName.trim() || undefined,
        });
      }
      onSuccess();
    } catch (err) {
      if (err instanceof ApiError || err instanceof Error) {
        setError(err.message);
      } else {
        setError('An unexpected error occurred. Please try again.');
      }
    } finally {
      setLoading(false);
    }
  };

  const handleForgot = async (e: React.FormEvent) => {
    e.preventDefault();
    if (loading) return;
    setError(null);
    setLoading(true);
    try {
      const result = await apiClient.forgotPassword(email.trim());
      setForgotSent(result.message);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Could not send the reset link. Please try again.'
      );
    } finally {
      setLoading(false);
    }
  };

  const toggleMode = () => {
    setMode((prev) => (prev === 'login' ? 'register' : 'login'));
    setError(null);
    setShowForgot(false);
    setForgotSent(null);
  };

  const describedBy =
    [error ? 'auth-form-error' : null, mode === 'register' ? 'password-hint' : null]
      .filter(Boolean)
      .join(' ') || undefined;

  return (
    <div className="bg-white dark:bg-slate-800 rounded-xl border border-slate-200 dark:border-slate-700 shadow-sm p-6 sm:p-8 max-w-md mx-auto w-full">
      <div className="text-center mb-6">
        <h2 className="text-2xl font-bold text-slate-900 dark:text-slate-100">
          {mode === 'login' ? 'Sign in to Omnexa' : 'Create an account'}
        </h2>
        <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
          {mode === 'login'
            ? 'Enter your credentials to access your dashboard'
            : 'Get started with your Omnexa workspace'}
        </p>
      </div>

      {error && (
        <div
          id="auth-form-error"
          role="alert"
          className="mb-6 p-4 rounded-lg bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 text-sm text-red-700 dark:text-red-300"
        >
          {error}
        </div>
      )}

      <form
        onSubmit={(e) => {
          void handleSubmit(e);
        }}
        className="space-y-4"
      >
        {mode === 'register' && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label htmlFor="first-name-input" className={labelClass}>
                First Name
              </label>
              <input
                id="first-name-input"
                name="firstName"
                type="text"
                autoComplete="given-name"
                value={firstName}
                onChange={(e) => setFirstName(e.target.value)}
                disabled={loading}
                className={inputClass}
                placeholder="e.g. Jane"
              />
            </div>
            <div>
              <label htmlFor="last-name-input" className={labelClass}>
                Last Name
              </label>
              <input
                id="last-name-input"
                name="lastName"
                type="text"
                autoComplete="family-name"
                value={lastName}
                onChange={(e) => setLastName(e.target.value)}
                disabled={loading}
                className={inputClass}
                placeholder="e.g. Doe"
              />
            </div>
          </div>
        )}
        <div>
          <label htmlFor="email-input" className={labelClass}>
            Email address
          </label>
          <input
            id="email-input"
            name="email"
            type="email"
            required
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            disabled={loading}
            aria-invalid={error ? true : undefined}
            aria-describedby={error ? 'auth-form-error' : undefined}
            className={inputClass}
            placeholder="you@company.com"
          />
        </div>

        <div>
          <label htmlFor="password-input" className={labelClass}>
            Password
          </label>
          <input
            id="password-input"
            name="password"
            type="password"
            required
            // Only enforce the length policy when creating a password;
            // a login minLength locks out legacy shorter passwords.
            minLength={mode === 'register' ? 8 : undefined}
            maxLength={128}
            autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            disabled={loading}
            aria-invalid={error ? true : undefined}
            aria-describedby={describedBy}
            className={inputClass}
            placeholder="••••••••"
          />
          {mode === 'register' && (
            <p id="password-hint" className="mt-1 text-xs text-slate-600 dark:text-slate-400">
              Use at least 8 characters. A longer phrase with numbers or symbols is stronger.
            </p>
          )}
        </div>

        <button type="submit" disabled={loading} className={`${primaryButtonClass} w-full mt-2`}>
          {loading
            ? mode === 'login'
              ? 'Signing in...'
              : 'Creating account...'
            : mode === 'login'
              ? 'Sign In'
              : 'Create Account'}
        </button>
      </form>

      {mode === 'login' && (
        <div className="mt-4 text-center">
          <button
            type="button"
            onClick={() => {
              setShowForgot((value) => !value);
              setForgotSent(null);
              setError(null);
            }}
            aria-expanded={showForgot}
            className="inline-flex items-center min-h-[40px] px-2 text-sm font-medium text-primary-700 dark:text-primary-400 hover:underline focus:outline-none focus:ring-2 focus:ring-primary-500 rounded-lg"
          >
            Forgot your password?
          </button>
          {showForgot &&
            (forgotSent ? (
              <p role="status" className="mt-2 text-sm text-slate-600 dark:text-slate-400">
                {forgotSent} Check your inbox (and spam folder) for the reset link.
              </p>
            ) : (
              <form
                onSubmit={(e) => {
                  void handleForgot(e);
                }}
                className="mt-2 space-y-3 text-left"
              >
                <p className="text-sm text-slate-600 dark:text-slate-400">
                  Enter your account email and we will send a single-use reset link.
                </p>
                <button
                  type="submit"
                  disabled={loading || !email.trim()}
                  className={`${primaryButtonClass} w-full`}
                >
                  {loading ? 'Sending reset link…' : 'Send reset link'}
                </button>
              </form>
            ))}
        </div>
      )}

      <div className="mt-6 pt-4 border-t border-slate-200 dark:border-slate-700 text-center">
        <p className="text-sm text-slate-600 dark:text-slate-400">
          {mode === 'login' ? "Don't have an account yet?" : 'Already have an account?'}
          <button
            type="button"
            onClick={toggleMode}
            disabled={loading}
            className="ml-2 inline-flex items-center min-h-[40px] px-2 font-semibold text-primary-700 dark:text-primary-400 hover:underline focus:outline-none focus:ring-2 focus:ring-primary-500 rounded-lg"
          >
            {mode === 'login' ? 'Sign up' : 'Sign in'}
          </button>
        </p>
      </div>
    </div>
  );
}
