'use client';

import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect } from 'react';

import { PwaInstall } from '@/components/PwaInstall';
import { ErrorState, LoadingState } from '@/components/ui';
import { useAuth } from '@/lib/auth-context';

const NAV_ITEMS = [
  { href: '/', label: 'Dashboard' },
  { href: '/agents', label: 'Agents' },
  { href: '/files', label: 'Files' },
  { href: '/memory', label: 'Memory' },
  { href: '/chat', label: 'Chat' },
  { href: '/understand', label: 'Understand' },
  { href: '/audit', label: 'Audit' },
  { href: '/billing', label: 'Billing' },
  { href: '/settings', label: 'Settings' },
] as const;

/**
 * Authenticated app shell: navigation, install button, user + logout.
 * Unauthenticated visitors are redirected to /login?next=<path>.
 */
export function AppShell({ children }: { children: React.ReactNode }) {
  const { status, user, error, refresh, logout } = useAuth();
  const pathname = usePathname();
  const router = useRouter();

  useEffect(() => {
    if (status === 'anon') {
      const next = pathname && pathname !== '/' ? `?next=${encodeURIComponent(pathname)}` : '';
      router.replace(`/login${next}`);
    }
  }, [status, pathname, router]);

  if (status === 'loading' || status === 'anon') {
    return (
      <main id="main-content" tabIndex={-1} className="min-h-screen p-4 md:p-8">
        <div className="max-w-4xl mx-auto">
          <LoadingState
            label={
              status === 'loading'
                ? 'Checking session… the server may be waking up, this can take a minute.'
                : 'Redirecting to sign in…'
            }
          />
        </div>
      </main>
    );
  }

  if (status === 'error') {
    return (
      <main id="main-content" tabIndex={-1} className="min-h-screen p-4 md:p-8">
        <div className="max-w-4xl mx-auto">
          <ErrorState
            title="Could not verify your session"
            message={error ?? 'The API did not respond.'}
            onRetry={() => void refresh()}
          />
        </div>
      </main>
    );
  }

  const handleLogout = async () => {
    try {
      await logout();
    } finally {
      router.replace('/login');
    }
  };

  return (
    <div className="min-h-screen md:flex">
      <aside className="border-b md:border-b-0 md:border-r border-slate-200 dark:border-slate-800 md:w-60 md:shrink-0 md:min-h-screen p-4 flex md:flex-col gap-4">
        <div className="flex md:flex-col items-center md:items-start gap-4 flex-1">
          <Link
            href="/"
            className="inline-flex items-center min-h-[40px] text-xl font-bold text-slate-900 dark:text-slate-100"
          >
            OMNEXA
          </Link>
          <nav aria-label="Primary" className="flex md:flex-col gap-1 flex-wrap">
            {NAV_ITEMS.map((item) => {
              const active = item.href === '/' ? pathname === '/' : pathname?.startsWith(item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  aria-current={active ? 'page' : undefined}
                  className={`inline-flex items-center min-h-[40px] px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                    active
                      ? 'bg-primary-600 text-white'
                      : 'text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800'
                  }`}
                >
                  {item.label}
                </Link>
              );
            })}
          </nav>
        </div>
        <div className="flex md:flex-col items-center md:items-start gap-3">
          <PwaInstall />
          {user?.email && (
            <span className="text-sm text-slate-600 dark:text-slate-300 break-all">
              {user.email}
            </span>
          )}
          <button
            type="button"
            onClick={() => void handleLogout()}
            className="inline-flex items-center min-h-[40px] px-3 py-2 text-sm font-medium text-slate-700 dark:text-slate-200 hover:text-red-700 dark:hover:text-red-400 border border-slate-300 dark:border-slate-600 rounded-lg hover:border-red-300 dark:hover:border-red-800 transition-colors"
          >
            Logout
          </button>
        </div>
      </aside>
      <main id="main-content" tabIndex={-1} className="flex-1 p-4 md:p-8 min-w-0">
        <div className="max-w-5xl mx-auto">{children}</div>
      </main>
    </div>
  );
}
