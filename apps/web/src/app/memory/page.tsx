import type { Metadata } from 'next';

import { AppShell } from '@/components/AppShell';
import { MemoryPanel } from '@/components/MemoryPanel';

export const metadata: Metadata = { title: 'Memory' };

export default function Page() {
  return (
    <AppShell>
      <MemoryPanel />
    </AppShell>
  );
}
