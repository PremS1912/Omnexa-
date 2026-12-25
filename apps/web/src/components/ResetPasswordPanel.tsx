'use client';

import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { useEffect, useState } from 'react';

import { inputClass, labelClass, primaryButtonClass } from '@/components/ui';
import { apiClient } from '@/lib/api-client';

export function ResetPasswordPanel() {
  const searchParams = useSearchParams();
  const token = searchParams.get('token') ?? '';
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  // Scrub the reset token from the URL/history after reading it.
  useEffect(() => {
    if (token && typeof window !== 'undefined') {
      window.history.replaceState(null, '', window.location.pathname);
    }
  }, [token]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (loading) return;
    setError(null);
    if (password !== confirm) {
      setError('Passwords do not match.');
      return;
    }
    setLoading(true);
    try {
      await apiClient.resetPassword(token, password);
      setDone(true);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'This reset link is invalid or has expired. Request a new one.'
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <main id="main-content" tabIndex={-1} className="min-h-screen p-4 md:p-8">
      <div className="bg-white dark:bg-slate-800 rounded-xl border border-slate-200 dark:border-slate-700 shadow-sm p-6 sm:p-8 max-w-md mx-auto w-full mt-10">
        <h1 className="text-2xl font-bold text-slate-900 dark:text-slate-100 text-center">
          Reset your password
        </h1>
        {done ? (
          <div className="mt-6 space-y-4 text-center">
            <p role="status" className="text-sm text-slate-600 dark:text-slate-400">
              Password updated. Sign in with your new password.
            </p>
            <Link href="/login" className={`${primaryButtonClass} inline-block w-full`}>
              Go to sign in
            </Link>
          </div>
        ) : !token ? (
          <div className="mt-6 space-y-4 text-center">
            <p role="alert" className="text-sm text-red-700 dark:text-red-300">
              This reset link is missing its token. Request a new link from the sign-in page.
            </p>
            <Link href="/login" className={`${primaryButtonClass} inline-block w-full`}>
              Back to sign in
            </Link>
          </div>
        ) : (
          <form
            onSubmit={(e) => {
              void handleSubmit(e);
            }}
            className="mt-6 space-y-4"
          >
            {error && (
              <div
                role="alert"
                className="p-4 rounded-lg bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 text-sm text-red-700 dark:text-red-300"
              >
                {error}
              </div>
            )}
            <div>
              <label htmlFor="new-password-input" className={labelClass}>
                New password
              </label>
              <input
                id="new-password-input"
                type="password"
                required
                minLength={8}
                maxLength={128}
                autoComplete="new-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                disabled={loading}
                className={inputClass}
                placeholder="••••••••"
              />
              <p className="mt-1 text-xs text-slate-600 dark:text-slate-400">
                Use at least 8 characters. A longer phrase with numbers or symbols is stronger.
              </p>
            </div>
            <div>
              <label htmlFor="confirm-password-input" className={labelClass}>
                Confirm new password
              </label>
              <input
                id="confirm-password-input"
                type="password"
                required
                minLength={8}
                maxLength={128}
                autoComplete="new-password"
                value={confirm}
                onChange={(e) => setConfirm(e.target.value)}
                disabled={loading}
                className={inputClass}
                placeholder="••••••••"
              />
            </div>
            <button type="submit" disabled={loading} className={`${primaryButtonClass} w-full`}>
              {loading ? 'Updating password…' : 'Set new password'}
            </button>
          </form>
        )}
      </div>
    </main>
  );
}
