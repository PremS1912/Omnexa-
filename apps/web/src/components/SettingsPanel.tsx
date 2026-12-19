'use client';

import { useCallback, useEffect, useState } from 'react';

import type { ProviderResponse, RagStatusResponse, SearchStatusResponse } from '@omnexa/contracts';

import { PwaInstall } from '@/components/PwaInstall';
import { EmptyState, LoadingState, PageHeader, cardClass, errorMessage } from '@/components/ui';
import { apiBaseUrl, apiClient } from '@/lib/api-client';
import type { OrganizationSummary } from '@/lib/api-client';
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

  const load = useCallback(async () => {
    const settle = async <T,>(promise: Promise<T>, set: (s: Section<T>) => void): Promise<void> => {
      try {
        set({ data: await promise, error: null, loading: false });
      } catch (err) {
        set({ data: null, error: errorMessage(err, 'Unavailable'), loading: false });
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
    ]);
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const name = [user?.first_name, user?.last_name].filter(Boolean).join(' ');

  return (
    <>
      <PageHeader title="Settings" description="Your profile, organization, and provider status." />
      <div className="space-y-6">
        <section aria-label="Profile" className={cardClass}>
          <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-100">Profile</h2>
          {user ? (
            <dl className="mt-2 text-sm text-slate-700 dark:text-slate-200 space-y-1">
              <div>
                <dt className="inline font-medium">Email: </dt>
                <dd className="inline">{user.email}</dd>
              </div>
              <div>
                <dt className="inline font-medium">Name: </dt>
                <dd className="inline">{name || 'Not set (no profile-edit API)'}</dd>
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
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Session tokens are kept in sessionStorage for this tab only (existing behaviour).
            </p>
          </div>
        </section>

        <section aria-label="Organizations" className={cardClass}>
          <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-100">
            Organizations
          </h2>
          {orgs.loading && <LoadingState label="Loading organizations…" />}
          {orgs.error && (
            <p className="mt-2 text-sm text-red-600 dark:text-red-400">
              Organizations unavailable: {orgs.error}
            </p>
          )}
          {orgs.data?.length === 0 && (
            <p className="mt-2 text-sm text-slate-500 dark:text-slate-400">
              You are not a member of any organization.
            </p>
          )}
          {orgs.data && orgs.data.length > 0 && (
            <ul className="mt-2 space-y-1 text-sm text-slate-700 dark:text-slate-200">
              {orgs.data.map((org) => (
                <li key={org.id}>
                  {org.name} <span className="text-slate-500">({org.slug})</span>
                  {org.role ? ` — role: ${org.role}` : ''}
                </li>
              ))}
            </ul>
          )}
        </section>

        <section aria-label="Provider status" className={cardClass}>
          <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-100">
            Provider status
          </h2>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
            API base: {apiBaseUrl || 'same origin (Next.js rewrite to the API)'}. There is no API
            endpoint reporting the AI gateway&apos;s configured provider, so chat and agent runs
            surface a 503 error themselves when no provider is configured — this page does not
            guess.
          </p>

          <h3 className="mt-4 font-medium text-slate-900 dark:text-slate-100">
            Provider catalog records
          </h3>
          {providers.loading && <LoadingState label="Loading providers…" />}
          {providers.error && (
            <p className="mt-2 text-sm text-red-600 dark:text-red-400">
              Provider catalog unavailable: {providers.error}
            </p>
          )}
          {providers.data?.length === 0 && (
            <div className="mt-2">
              <EmptyState
                title="No provider records"
                hint="The catalog is empty; this does not by itself configure the AI gateway."
              />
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
            <p className="mt-2 text-sm text-red-600 dark:text-red-400">
              Search status unavailable: {search.error}
            </p>
          )}
          {search.data && (
            <p className="mt-2 text-sm text-slate-700 dark:text-slate-200">
              {search.data.available
                ? `Available via ${search.data.provider ?? 'configured provider'}.`
                : `Unavailable${search.data.reason ? `: ${search.data.reason}` : ''}.`}
            </p>
          )}

          <h3 className="mt-4 font-medium text-slate-900 dark:text-slate-100">RAG embeddings</h3>
          {rag.loading && <LoadingState label="Loading RAG status…" />}
          {rag.error && (
            <p className="mt-2 text-sm text-red-600 dark:text-red-400">
              RAG status unavailable: {rag.error}
            </p>
          )}
          {rag.data && (
            <p className="mt-2 text-sm text-slate-700 dark:text-slate-200">
              {rag.data.embedding_provider} / {rag.data.embedding_model}
              {rag.data.embedding_is_dev_fallback
                ? ' — development fallback, not a real embedding model'
                : ''}
              {' · '}storage: {rag.data.vector_storage}
              {rag.data.pgvector_available ? ' (pgvector available)' : ' (no pgvector)'}
            </p>
          )}
        </section>
      </div>
    </>
  );
}
