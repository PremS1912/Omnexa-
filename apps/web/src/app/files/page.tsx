'use client';

import { AppShell } from '@/components/AppShell';
import { FilesPanel } from '@/components/FilesPanel';

export default function Page() {
  return (
    <AppShell>
      <FilesPanel />
    </AppShell>
  );
}
