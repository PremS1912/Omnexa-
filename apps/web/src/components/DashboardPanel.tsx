'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useCallback, useEffect, useRef, useState } from 'react';

import { AgentRuns } from '@/components/AgentRuns';
import { HealthStatus } from '@/components/HealthStatus';
import { JobsList } from '@/components/JobsList';
import { SelfHealingStatus } from '@/components/SelfHealingStatus';
import { PageHeader, cardClass, secondaryButtonClass } from '@/components/ui';
import { apiClient } from '@/lib/api-client';

interface SummaryCard {
  label: string;
  href: string;
  /** null = not loaded yet; 'unavailable' = that endpoint failed. */
  value: string | null;
}

// Counts are labelled honestly: only Memory has a real total endpoint.
// The rest are recent-page counts, shown with "+" when the page is full
// or the API says there are more. The summary requests are identical
// to the JobsList/AgentRuns requests below, and the API client dedupes
// identical in-flight GETs, so each endpoint is hit once.
const INITIAL_CARDS: SummaryCard[] = [
  { label: 'Jobs (recent)', href: '/#jobs-heading', value: null },
  { label: 'Agent runs (recent)', href: '/agents', value: null },
  { label: 'Files (recent)', href: '/files', value: null },
  { label: 'Memory records', href: '/memory', value: null },
  { label: 'Conversations (recent)', href: '/chat', value: null },
];

const RUNS_LIMIT = 50;
const FILES_LIMIT = 100;

export function DashboardPanel() {
  const [cards, setCards] = useState<SummaryCard[]>(INITIAL_CARDS);
  const router = useRouter();
  const sequence = useRef(0);

  const load = useCallback(async () => {
    const mine = ++sequence.current;
    const loads: Promise<string>[] = [
      apiClient
        .getJobs({ limit: 20 })
        .then((r) => (r.has_more ? `${r.items.length}+` : String(r.items.length))),
      apiClient
        .getAgentRuns(RUNS_LIMIT)
        .then((r) => (r.length >= RUNS_LIMIT ? `${r.length}+` : String(r.length))),
      apiClient
        .listFiles(FILES_LIMIT)
        .then((r) => (r.length >= FILES_LIMIT ? `${r.length}+` : String(r.length))),
      apiClient.listMemory(1).then((r) => String(r.total)),
      apiClient
        .listConversations()
        .then((r) => (r.has_more ? `${r.items.length}+` : String(r.items.length))),
    ];
    const results = await Promise.allSettled(loads);
    if (sequence.current !== mine) return;
    setCards((prev) =>
      prev.map((card, i) => {
        const result = results[i];
        return {
          ...card,
          value: result?.status === 'fulfilled' ? result.value : 'unavailable',
        };
      })
    );
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const handleUnauthorized = useCallback(() => {
    router.replace('/login');
  }, [router]);

  const anyUnavailable = cards.some((card) => card.value === 'unavailable');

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
              <p className="text-xs text-red-700 dark:text-red-400">Unavailable</p>
            )}
          </Link>
        ))}
      </section>
      {anyUnavailable && (
        <div className="-mt-4 mb-8">
          <button type="button" onClick={() => void load()} className={secondaryButtonClass}>
            Retry summary counts
          </button>
        </div>
      )}

      <section aria-labelledby="health-heading" className="mb-8">
        <h2 id="health-heading" className="sr-only">
          System Health
        </h2>
        <HealthStatus />
        <div className="mt-4">
          <SelfHealingStatus />
        </div>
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
