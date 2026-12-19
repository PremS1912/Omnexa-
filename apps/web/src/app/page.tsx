'use client';

import { useCallback, useEffect, useState } from 'react';

import { AgentRuns } from '@/components/AgentRuns';
import { AuthForm } from '@/components/AuthForm';
import { HealthStatus } from '@/components/HealthStatus';
import { JobsList } from '@/components/JobsList';
import { PwaInstall } from '@/components/PwaInstall';
import { apiClient } from '@/lib/api-client';

export default function HomePage() {
  const [isAuthenticated, setIsAuthenticated] = useState<boolean | null>(null);
  const [userEmail, setUserEmail] = useState<string | null>(null);

  useEffect(() => {
    const token = apiClient.getStoredAccessToken();
    if (token) {
      setIsAuthenticated(true);
      apiClient
        .getMe()
        .then((user) => setUserEmail(user.email))
        .catch(() => {
          // If token is invalid / expired, revert to unauthenticated
          setIsAuthenticated(false);
          setUserEmail(null);
        });
    } else {
      setIsAuthenticated(false);
    }
  }, []);

  const handleLoginSuccess = () => {
    setIsAuthenticated(true);
    apiClient
      .getMe()
      .then((user) => setUserEmail(user.email))
      .catch(() => {
        // Continue even if getMe fails immediately
      });
  };

  const handleLogout = async () => {
    await apiClient.logout();
    setIsAuthenticated(false);
    setUserEmail(null);
  };

  const handleUnauthorized = useCallback(() => {
    setIsAuthenticated(false);
    setUserEmail(null);
  }, []);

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

          <div className="flex items-center gap-4">
            <PwaInstall />
            {isAuthenticated && (
              <>
                {userEmail && (
                  <span className="text-sm font-medium text-slate-600 dark:text-slate-300">
                    {userEmail}
                  </span>
                )}
                <button
                  onClick={() => void handleLogout()}
                  className="px-3 py-1.5 text-sm font-medium text-slate-700 dark:text-slate-200 hover:text-red-600 dark:hover:text-red-400 border border-slate-300 dark:border-slate-600 rounded-lg hover:border-red-300 dark:hover:border-red-800 transition-colors"
                >
                  Logout
                </button>
              </>
            )}
          </div>
        </header>

        <section aria-labelledby="health-heading">
          <h2 id="health-heading" className="sr-only">
            System Health
          </h2>
          <HealthStatus />
        </section>

        {isAuthenticated === null ? (
          <div className="bg-white dark:bg-slate-800 rounded-lg border border-slate-200 dark:border-slate-700 p-8 text-center">
            <div className="inline-block animate-spin h-6 w-6 border-2 border-primary-500 border-t-transparent rounded-full" />
            <p className="mt-2 text-sm text-slate-500">Checking session...</p>
          </div>
        ) : isAuthenticated ? (
          <section aria-labelledby="jobs-heading" className="space-y-4">
            <div className="flex items-center justify-between">
              <h2
                id="jobs-heading"
                className="text-xl font-semibold text-slate-900 dark:text-slate-100"
              >
                Jobs
              </h2>
            </div>
            <JobsList onUnauthorized={handleUnauthorized} />
            <h2 className="text-xl font-semibold text-slate-900 dark:text-slate-100 pt-4">
              Agent runs
            </h2>
            <AgentRuns onUnauthorized={handleUnauthorized} />
          </section>
        ) : (
          <section aria-labelledby="auth-heading" className="py-4">
            <h2 id="auth-heading" className="sr-only">
              Authentication
            </h2>
            <AuthForm onSuccess={handleLoginSuccess} />
          </section>
        )}
      </div>
    </main>
  );
}
