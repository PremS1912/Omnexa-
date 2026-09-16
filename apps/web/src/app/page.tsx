'use client';

import { useState, useEffect } from 'react';
import { HealthStatus } from '@/components/HealthStatus';
import { JobsList } from '@/components/JobsList';

export default function HomePage() {
  return (
    <main className="min-h-screen p-4 md:p-8">
      <div className="max-w-4xl mx-auto space-y-8">
        <header className="text-center">
          <h1 className="text-3xl md:text-4xl font-bold text-slate-900 dark:text-slate-100">
            OMNEXA
          </h1>
          <p className="mt-2 text-slate-600 dark:text-slate-400">
            AI-powered growth operating system
          </p>
        </header>

        <section aria-labelledby="health-heading">
          <h2 id="health-heading" className="sr-only">
            System Health
          </h2>
          <HealthStatus />
        </section>

        <section aria-labelledby="jobs-heading">
          <h2 id="jobs-heading" className="text-xl font-semibold text-slate-900 dark:text-slate-100">
            Jobs
          </h2>
          <JobsList />
        </section>
      </div>
    </main>
  );
}