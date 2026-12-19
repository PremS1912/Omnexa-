'use client';

import { AgentsPanel } from '@/components/AgentsPanel';
import { AppShell } from '@/components/AppShell';

export default function Page() {
  return (
    <AppShell>
      <AgentsPanel />
    </AppShell>
  );
}
