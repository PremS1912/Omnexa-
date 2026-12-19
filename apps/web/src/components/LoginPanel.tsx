'use client';

import { useRouter, useSearchParams } from 'next/navigation';
import { useEffect, useState } from 'react';

import { AuthForm } from '@/components/AuthForm';
import { PwaInstall } from '@/components/PwaInstall';
import { ErrorState, LoadingState } from '@/components/ui';
import { useAuth } from '@/lib/auth-context';
import { safeNext } from '@/lib/safe-next';

export function LoginPanel() {
  const { status, refresh } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();
  const next = safeNext(searchParams.get('next'));
  const [verifyError, setVerifyError] = useState<string | null>(null);
  const [verifying, setVerifying] = useState(false);

  useEffect(() => {
    if (status === 'authed') router.replace(next);
  }, [status, next, router]);

  const handleSuccess = () => {
    // Navigate only after the session check confirms the login;
    // a token the API then rejects must not bounce through the app.
    setVerifying(true);
    setVerifyError(null);
    void refresh()
      .then((user) => {
        if (user) {
          router.replace(next);
        } else {
          setVerifyError('You signed in, but the session could not be verified. Please try again.');
        }
      })
      .finally(() => setVerifying(false));
  };

  return (
    <main id="main-content" tabIndex={-1} className="min-h-screen p-4 md:p-8">
      <div className="max-w-4xl mx-auto space-y-8">
        <header className="flex flex-col sm:flex-row items-center justify-between gap-4 border-b border-slate-200 dark:border-slate-800 pb-6">
          <div>
            <h1 className="text-3xl md:text-4xl font-bold text-slate-900 dark:text-slate-100">
              OMNEXA
            </h1>
            <p className="mt-1 text-slate-600 dark:text-slate-400">
              AI-powered growth operating system
            </p>
          </div>
          <PwaInstall />
        </header>
        {status === 'loading' || status === 'authed' || verifying ? (
          <LoadingState label="Checking session…" />
        ) : (
          <section aria-labelledby="auth-heading" className="py-4">
            <h2 id="auth-heading" className="sr-only">
              Authentication
            </h2>
            {verifyError && (
              <div className="mb-4 max-w-md mx-auto">
                <ErrorState title="Session check failed" message={verifyError} />
              </div>
            )}
            <AuthForm onSuccess={handleSuccess} />
          </section>
        )}
      </div>
    </main>
  );
}
