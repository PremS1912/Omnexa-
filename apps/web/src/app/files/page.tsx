import type { Metadata } from 'next';

import { AppShell } from '@/components/AppShell';
import { FilesPanel } from '@/components/FilesPanel';

export const metadata: Metadata = { title: 'Files & RAG' };

export default function Page() {
  return (
    <AppShell>
      <FilesPanel />
    </AppShell>
  );
}
