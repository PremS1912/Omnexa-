import type { Metadata } from 'next';

import { AppShell } from '@/components/AppShell';
import { AuditPanel } from '@/components/AuditPanel';
export const metadata: Metadata = { title: 'Website Audit' };
export default function Page() {
  return (
    <AppShell>
      <AuditPanel />
    </AppShell>
  );
}
