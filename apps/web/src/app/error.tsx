'use client';

import { useEffect } from 'react';

import { primaryButtonClass, secondaryButtonClass } from '@/components/ui';

export default function ErrorPage({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    // Surface in the console for debugging; the UI stays generic.
    console.error(error);
  }, [error]);

  return (
    <main id="main-content" tabIndex={-1} className="min-h-screen p-4 md:p-8">
      <div className="max-w-xl mx-auto" role="alert">
        <h1 className="text-2xl font-bold text-slate-900 dark:text-slate-100">
          Something went wrong
        </h1>
        <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">
          This page hit an unexpected error. Your data is safe; try again, or go back to the
          dashboard.
        </p>
        <div className="mt-6 flex flex-wrap gap-3">
          <button type="button" onClick={reset} className={primaryButtonClass}>
            Try again
          </button>
          <a href="/" className={secondaryButtonClass}>
            Go to dashboard
          </a>
        </div>
      </div>
    </main>
  );
}
