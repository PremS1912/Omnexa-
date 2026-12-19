'use client';

import { AppShell } from '@/components/AppShell';
import { MemoryPanel } from '@/components/MemoryPanel';

export default function Page() {
  return (
    <AppShell>
      <MemoryPanel />
    </AppShell>
  );
}
