import type { Metadata } from 'next';

import { AppShell } from '@/components/AppShell';
import { DashboardPanel } from '@/components/DashboardPanel';

export const metadata: Metadata = { title: 'Dashboard' };

export default function Page() {
  return (
    <AppShell>
      <DashboardPanel />
    </AppShell>
  );
}
