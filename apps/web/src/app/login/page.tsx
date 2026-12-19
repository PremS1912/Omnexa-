'use client';

import { useRouter, useSearchParams } from 'next/navigation';
import { Suspense, useEffect } from 'react';

import { AuthForm } from '@/components/AuthForm';
import { PwaInstall } from '@/components/PwaInstall';
import { LoadingState } from '@/components/ui';
import { useAuth } from '@/lib/auth-context';

function safeNext(raw: string | null): string {
  // Only same-origin paths; never an open redirect.
  if (raw && raw.startsWith('/') && !raw.startsWith('//')) return raw;
  return '/';
}

function LoginInner() {
  const { status, refresh } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();
  const next = safeNext(searchParams.get('next'));

  useEffect(() => {
    if (status === 'authed') router.replace(next);
  }, [status, next, router]);

  const handleSuccess = () => {
    void refresh().then(() => router.replace(next));
  };

  return (
    <main className="min-h-screen p-4 md:p-8">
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
        {status === 'loading' || status === 'authed' ? (
          <LoadingState label="Checking session…" />
        ) : (
          <section aria-labelledby="auth-heading" className="py-4">
            <h2 id="auth-heading" className="sr-only">
              Authentication
            </h2>
            <AuthForm onSuccess={handleSuccess} />
          </section>
        )}
      </div>
    </main>
  );
}

export default function LoginPage() {
  return (
    <Suspense fallback={<LoadingState label="Loading sign in…" />}>
      <LoginInner />
    </Suspense>
  );
}
