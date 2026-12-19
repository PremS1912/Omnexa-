import Link from 'next/link';

import { primaryButtonClass } from '@/components/ui';

export default function NotFound() {
  return (
    <main id="main-content" tabIndex={-1} className="min-h-screen p-4 md:p-8">
      <div className="max-w-xl mx-auto">
        <h1 className="text-2xl font-bold text-slate-900 dark:text-slate-100">Page not found</h1>
        <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">
          The page you are looking for does not exist or has moved.
        </p>
        <div className="mt-6">
          <Link href="/" className={primaryButtonClass}>
            Go to dashboard
          </Link>
        </div>
      </div>
    </main>
  );
}
