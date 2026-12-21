import type { Metadata } from 'next';
import { Suspense } from 'react';

import { ResetPasswordPanel } from '@/components/ResetPasswordPanel';
import { LoadingState } from '@/components/ui';

export const metadata: Metadata = { title: 'Reset password' };

export default function ResetPasswordPage() {
  return (
    <Suspense fallback={<LoadingState label="Loading password reset…" />}>
      <ResetPasswordPanel />
    </Suspense>
  );
}
