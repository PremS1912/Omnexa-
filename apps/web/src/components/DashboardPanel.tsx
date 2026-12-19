'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useCallback, useEffect, useState } from 'react';

import { AgentRuns } from '@/components/AgentRuns';
import { HealthStatus } from '@/components/HealthStatus';
import { JobsList } from '@/components/JobsList';
import { PageHeader, cardClass } from '@/components/ui';
import { apiClient } from '@/lib/api-client';

interface SummaryCard {
  label: string;
  href: string;
  /** null = not loaded yet; 'unavailable' = that endpoint failed. */
  value: number | 'unavailable' | null;
}

const INITIAL_CARDS: SummaryCard[] = [
  { label: 'Jobs (latest page)', href: '/', value: null },
  { label: 'Agent runs', href: '/agents', value: null },
  { label: 'Files', href: '/files', value: null },
  { label: 'Memory records', href: '/memory', value: null },
  { label: 'Conversations', href: '/chat', value: null },
];

export function DashboardPanel() {
  const [cards, setCards] = useState<SummaryCard[]>(INITIAL_CARDS);
  const router = useRouter();

  useEffect(() => {
    let cancelled = false;
    const loads: Promise<number>[] = [
      apiClient.getJobs({ limit: 20 }).then((r) => r.items.length),
      apiClient.getAgentRuns().then((r) => r.length),
      apiClient.listFiles().then((r) => r.length),
      apiClient.listMemory(1).then((r) => r.total),
      apiClient.listConversations().then((r) => r.items.length),
    ];
    void Promise.allSettled(loads).then((results) => {
      if (cancelled) return;
      setCards((prev) =>
        prev.map((card, i) => {
          const result = results[i];
          return {
            ...card,
            value: result?.status === 'fulfilled' ? result.value : 'unavailable',
          };
        })
      );
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const handleUnauthorized = useCallback(() => {
    router.replace('/login');
  }, [router]);

  return (
    <>
      <PageHeader title="Dashboard" description="AI-powered growth operating system" />
      <section aria-label="Summary" className="grid grid-cols-2 md:grid-cols-5 gap-4 mb-8">
        {cards.map((card) => (
          <Link
            key={card.label}
            href={card.href}
            className={`${cardClass} hover:border-primary-400`}
          >
            <p className="text-2xl font-bold text-slate-900 dark:text-slate-100">
              {card.value === null ? '…' : card.value === 'unavailable' ? '—' : card.value}
            </p>
            <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">{card.label}</p>
            {card.value === 'unavailable' && (
              <p className="text-xs text-red-600 dark:text-red-400">Unavailable</p>
            )}
          </Link>
        ))}
      </section>

      <section aria-labelledby="health-heading" className="mb-8">
        <h2 id="health-heading" className="sr-only">
          System Health
        </h2>
        <HealthStatus />
      </section>

      <section aria-labelledby="jobs-heading" className="space-y-4">
        <h2 id="jobs-heading" className="text-xl font-semibold text-slate-900 dark:text-slate-100">
          Jobs
        </h2>
        <JobsList onUnauthorized={handleUnauthorized} />
        <h2 className="text-xl font-semibold text-slate-900 dark:text-slate-100 pt-4">
          Agent runs
        </h2>
        <AgentRuns onUnauthorized={handleUnauthorized} />
      </section>
    </>
  );
}
