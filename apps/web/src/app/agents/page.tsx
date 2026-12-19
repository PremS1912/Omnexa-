import type { Metadata } from 'next';

import { AgentsPanel } from '@/components/AgentsPanel';
import { AppShell } from '@/components/AppShell';

export const metadata: Metadata = { title: 'Agents' };

export default function Page() {
  return (
    <AppShell>
      <AgentsPanel />
    </AppShell>
  );
}
