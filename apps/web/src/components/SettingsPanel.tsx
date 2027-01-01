'use client';

import { useCallback, useEffect, useState } from 'react';

import type { ProviderResponse, RagStatusResponse, SearchStatusResponse } from '@omnexa/contracts';

import { PwaInstall } from '@/components/PwaInstall';
import {
  EmptyState,
  LoadingState,
  PageHeader,
  cardClass,
  errorMessage,
  secondaryButtonClass,
} from '@/components/ui';
import { apiClient } from '@/lib/api-client';
import type { MailStatus, OrganizationSummary } from '@/lib/api-client';
import { useAuth } from '@/lib/auth-context';

interface Section<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
}

function initial<T>(): Section<T> {
  return { data: null, error: null, loading: true };
}

export function SettingsPanel() {
  const { user } = useAuth();
  const [orgs, setOrgs] = useState<Section<OrganizationSummary[]>>(initial);
  const [providers, setProviders] = useState<Section<ProviderResponse[]>>(initial);
  const [search, setSearch] = useState<Section<SearchStatusResponse>>(initial);
  const [rag, setRag] = useState<Section<RagStatusResponse>>(initial);
  const [mail, setMail] = useState<Section<MailStatus>>(initial);

  const load = useCallback(async () => {
    const settle = async <T,>(
      promise: Promise<T>,
      set: React.Dispatch<React.SetStateAction<Section<T>>>
    ): Promise<void> => {
      try {
        const data = await promise;
        set({ data, error: null, loading: false });
      } catch (err) {
        // Keep last good data; only the error note updates.
        set((prev) => ({
          data: prev.data,
          error: errorMessage(err, 'Unavailable'),
          loading: false,
        }));
      }
    };
    await Promise.all([
      settle(
        apiClient.getMyOrganizations().then((r) => r.organizations),
        setOrgs
      ),
      settle(apiClient.listProviders(), setProviders),
      settle(apiClient.searchStatus(), setSearch),
      settle(apiClient.ragStatus(), setRag),
      settle(apiClient.mailStatus(), setMail),
    ]);
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const name = [user?.first_name, user?.last_name].filter(Boolean).join(' ');

  return (
    <>
      <PageHeader
        title="Settings"
        description="Your profile, organization, and provider status. These are read-only: the API has no profile, organization, or provider edit endpoints yet."
      />
      <div className="mb-6">
        <button type="button" onClick={() => void load()} className={secondaryButtonClass}>
          Refresh settings
        </button>
      </div>
      <div className="space-y-6">
        <section aria-label="Profile" className={cardClass}>
          <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-100">
            Profile{' '}
            <span className="text-sm font-normal text-slate-600 dark:text-slate-400">
              (read-only)
            </span>
          </h2>
          {user ? (
            <dl className="mt-2 text-sm text-slate-700 dark:text-slate-200 space-y-1">
              <div>
                <dt className="inline font-medium">Email: </dt>
                <dd className="inline">{user.email}</dd>
              </div>
              <div>
                <dt className="inline font-medium">Name: </dt>
                <dd className="inline">{name || 'Not set'}</dd>
              </div>
              <div>
                <dt className="inline font-medium">User ID: </dt>
                <dd className="inline font-mono text-xs">{user.id}</dd>
              </div>
            </dl>
          ) : (
            <LoadingState label="Loading profile…" />
          )}
          <div className="mt-4 flex items-center gap-3">
            <PwaInstall />
            <p className="text-xs text-slate-600 dark:text-slate-400">
              Your access token is kept in memory only; the refresh token is an httpOnly cookie the
              page cannot read.
            </p>
          </div>
        </section>

        <section aria-label="Organizations" className={cardClass}>
          <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-100">
            Organizations{' '}
            <span className="text-sm font-normal text-slate-600 dark:text-slate-400">
              (read-only)
            </span>
          </h2>
          {orgs.loading && <LoadingState label="Loading organizations…" />}
          {orgs.error && (
            <p role="alert" className="mt-2 text-sm text-red-700 dark:text-red-400">
              Organizations unavailable: {orgs.error}
            </p>
          )}
          {orgs.data?.length === 0 && (
            <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">
              You are not a member of any organization.
            </p>
          )}
          {orgs.data && orgs.data.length > 0 && (
            <ul className="mt-2 space-y-1 text-sm text-slate-700 dark:text-slate-200">
              {orgs.data.map((org) => (
                <li key={org.id}>
                  {org.name}{' '}
                  <span className="text-slate-600 dark:text-slate-400">({org.slug})</span>
                  {org.role ? ` — role: ${org.role}` : ''}
                </li>
              ))}
            </ul>
          )}
        </section>

        <section aria-label="Provider status" className={cardClass}>
          <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-100">
            Provider status{' '}
            <span className="text-sm font-normal text-slate-600 dark:text-slate-400">
              (read-only)
            </span>
          </h2>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
            AI and search availability for your workspace.
          </p>

          <h3 className="mt-4 font-medium text-slate-900 dark:text-slate-100">AI providers</h3>
          {providers.loading && <LoadingState label="Loading providers…" />}
          {providers.error && (
            <p role="alert" className="mt-2 text-sm text-red-700 dark:text-red-400">
              Provider catalog unavailable: {providers.error}
            </p>
          )}
          {providers.data?.length === 0 && (
            <div className="mt-2">
              <EmptyState title="No provider records" hint="No AI provider is set up yet." />
            </div>
          )}
          {providers.data && providers.data.length > 0 && (
            <ul className="mt-2 space-y-1 text-sm text-slate-700 dark:text-slate-200">
              {providers.data.map((provider) => (
                <li key={provider.id}>
                  {provider.display_name} ({provider.name}) —{' '}
                  {provider.is_active ? 'active' : 'inactive'}
                  {provider.description ? `: ${provider.description}` : ''}
                </li>
              ))}
            </ul>
          )}

          <h3 className="mt-4 font-medium text-slate-900 dark:text-slate-100">Web search</h3>
          {search.loading && <LoadingState label="Loading search status…" />}
          {search.error && (
            <p role="alert" className="mt-2 text-sm text-red-700 dark:text-red-400">
              Search status unavailable: {search.error}
            </p>
          )}
          {search.data && (
            <p className="mt-2 text-sm text-slate-700 dark:text-slate-200">
              {search.data.available
                ? `Available (${search.data.provider ?? 'configured'}).`
                : 'Unavailable right now.'}
            </p>
          )}

          <h3 className="mt-4 font-medium text-slate-900 dark:text-slate-100">Document search</h3>
          {rag.loading && <LoadingState label="Loading RAG status…" />}
          {rag.error && (
            <p role="alert" className="mt-2 text-sm text-red-700 dark:text-red-400">
              RAG status unavailable: {rag.error}
            </p>
          )}
          {rag.data && (
            <p className="mt-2 text-sm text-slate-700 dark:text-slate-200">
              {rag.data.embedding_is_dev_fallback
                ? 'Basic search is active.'
                : 'Smart document search is active.'}
            </p>
          )}
          <h3 className="mt-4 font-medium text-slate-900 dark:text-slate-100">
            Password-reset email
          </h3>
          {mail.loading && <LoadingState label="Loading mail status…" />}
          {mail.error && (
            <p role="alert" className="mt-2 text-sm text-red-700 dark:text-red-400">
              Mail status unavailable: {mail.error}
            </p>
          )}
          {mail.data && (
            <p className="mt-2 text-sm text-slate-700 dark:text-slate-200">
              {mail.data.configured
                ? `Configured via ${mail.data.provider ?? 'mail provider'}.`
                : `Not configured. Owner must set one of: SMTP_HOST + SMTP_FROM (or RESEND_API_KEY + RESEND_FROM). Missing: ${mail.data.missing_env.join(', ')}`}
            </p>
          )}
        </section>
      </div>
    </>
  );
}
