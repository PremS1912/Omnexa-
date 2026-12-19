'use client';

import { AppShell } from '@/components/AppShell';
import { SettingsPanel } from '@/components/SettingsPanel';

export default function Page() {
  return (
    <AppShell>
      <SettingsPanel />
    </AppShell>
  );
}
