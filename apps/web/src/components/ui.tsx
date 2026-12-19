'use client';

export const cardClass =
  'bg-white dark:bg-slate-800 rounded-lg border border-slate-200 dark:border-slate-700 p-6';
// placeholder-slate-500 (4.76:1 on white) / dark:placeholder-slate-400
// (6.96:1 on slate-900); py-2.5 keeps the target >= 40px tall.
export const inputClass =
  'w-full px-3 py-2.5 min-h-[40px] rounded-lg border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 placeholder-slate-500 dark:placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-primary-500 text-sm disabled:opacity-50';
export const labelClass = 'block text-sm font-medium text-slate-700 dark:text-slate-300 mb-1';
// primary-600 is #0369a1: white text is 5.93:1 (WCAG AA). min-h 40px.
export const primaryButtonClass =
  'inline-flex items-center justify-center min-h-[40px] px-4 py-2.5 bg-primary-600 hover:bg-primary-700 text-white text-sm font-medium rounded-lg transition-colors disabled:opacity-50';
export const secondaryButtonClass =
  'inline-flex items-center justify-center min-h-[40px] px-3 py-2 text-sm font-medium text-slate-700 dark:text-slate-200 border border-slate-300 dark:border-slate-600 rounded-lg hover:border-primary-400 transition-colors disabled:opacity-50';

export function PageHeader({ title, description }: { title: string; description?: string }) {
  return (
    <div className="mb-6">
      <h1 className="text-2xl md:text-3xl font-bold text-slate-900 dark:text-slate-100">{title}</h1>
      {description && (
        <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">{description}</p>
      )}
    </div>
  );
}

export function LoadingState({ label }: { label: string }) {
  return (
    <div className={cardClass} role="status" aria-label={label}>
      <div
        aria-hidden="true"
        className="inline-block animate-spin h-5 w-5 border-2 border-primary-500 border-t-transparent rounded-full"
      />
      <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">{label}</p>
    </div>
  );
}

export function EmptyState({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className={`${cardClass} text-center`}>
      <p className="text-sm font-medium text-slate-700 dark:text-slate-200">{title}</p>
      {hint && <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">{hint}</p>}
    </div>
  );
}

export function ErrorState({
  title,
  message,
  onRetry,
  retryLabel,
  id,
}: {
  title: string;
  message: string;
  onRetry?: () => void;
  retryLabel?: string;
  id?: string;
}) {
  return (
    <div
      id={id}
      role="alert"
      className="bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg p-6"
    >
      <p className="text-sm text-red-700 dark:text-red-300">
        {title}: {message}
      </p>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="mt-4 inline-flex items-center min-h-[40px] px-4 py-2.5 bg-red-700 text-white text-sm rounded-lg hover:bg-red-800 transition-colors"
        >
          {retryLabel ?? 'Retry'}
        </button>
      )}
    </div>
  );
}

export function errorMessage(err: unknown, fallback: string): string {
  return err instanceof Error && err.message ? err.message : fallback;
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KiB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MiB`;
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return '—';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}
