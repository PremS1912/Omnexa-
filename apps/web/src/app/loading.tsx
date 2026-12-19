import { LoadingState } from '@/components/ui';

export default function Loading() {
  return (
    <main id="main-content" tabIndex={-1} className="min-h-screen p-4 md:p-8">
      <div className="max-w-4xl mx-auto">
        <LoadingState label="Loading…" />
      </div>
    </main>
  );
}
