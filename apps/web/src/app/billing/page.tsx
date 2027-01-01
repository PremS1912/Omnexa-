import type { Metadata } from 'next';

import { AppShell } from '@/components/AppShell';
import { BillingPanel } from '@/components/BillingPanel';
export const metadata: Metadata = { title: 'Billing' };
export default function Page() {
  return (
    <AppShell>
      <BillingPanel />
    </AppShell>
  );
}
