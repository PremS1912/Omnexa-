import type { Metadata } from 'next';

import { AppShell } from '@/components/AppShell';
import { UnderstandPanel } from '@/components/UnderstandPanel';
export const metadata: Metadata = { title: 'Understand Me' };
export default function Page() {
  return (
    <AppShell>
      <UnderstandPanel />
    </AppShell>
  );
}
