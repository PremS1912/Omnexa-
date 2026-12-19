import type { Metadata } from 'next';
import { Suspense } from 'react';

import { LoginPanel } from '@/components/LoginPanel';
import { LoadingState } from '@/components/ui';

export const metadata: Metadata = { title: 'Sign in' };

export default function LoginPage() {
  return (
    <Suspense fallback={<LoadingState label="Loading sign in…" />}>
      <LoginPanel />
    </Suspense>
  );
}
