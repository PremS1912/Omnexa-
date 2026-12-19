'use client';

import { AppShell } from '@/components/AppShell';
import { DashboardPanel } from '@/components/DashboardPanel';

export default function HomePage() {
  return (
    <AppShell>
      <DashboardPanel />
    </AppShell>
  );
}
