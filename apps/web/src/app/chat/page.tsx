import type { Metadata } from 'next';

import { AppShell } from '@/components/AppShell';
import { ChatPanel } from '@/components/ChatPanel';

export const metadata: Metadata = { title: 'Chat' };

export default function Page() {
  return (
    <AppShell>
      <ChatPanel />
    </AppShell>
  );
}
