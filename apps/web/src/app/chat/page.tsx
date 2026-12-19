'use client';

import { AppShell } from '@/components/AppShell';
import { ChatPanel } from '@/components/ChatPanel';

export default function Page() {
  return (
    <AppShell>
      <ChatPanel />
    </AppShell>
  );
}
