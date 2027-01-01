'use client';
import { useCallback, useEffect, useState } from 'react';

import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  cardClass,
  errorMessage,
  inputClass,
  labelClass,
  primaryButtonClass,
} from '@/components/ui';
import { apiClient, type AuditReport } from '@/lib/api-client';

export function AuditPanel() {
  const [url, setUrl] = useState('');
  const [items, setItems] = useState<AuditReport[] | null>(null);
  const [current, setCurrent] = useState<AuditReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    try {
      const r = await apiClient.listAudits();
      setItems(r.items);
      if (r.items[0]) setCurrent(r.items[0]);
    } catch (e) {
      setError(errorMessage(e, 'Failed to load audits'));
      setItems([]);
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load]);
  const run = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!url.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      const r = await apiClient.createAudit(url.trim());
      setCurrent(r);
      await load();
    } catch (err) {
      setError(errorMessage(err, 'Audit failed'));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <PageHeader
        title="Website Audit"
        description="Enter a public website URL. OMNEXA checks homepage, robots.txt, sitemap and sampled pages, then scores content, UX, SEO, trust and performance signals."
      />
      <form onSubmit={(e) => void run(e)} className={`${cardClass} mb-6 space-y-3`}>
        <label className={labelClass} htmlFor="audit-url">
          Website URL
        </label>
        <input
          id="audit-url"
          className={inputClass}
          placeholder="https://example.com"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
        />
        <button className={primaryButtonClass} disabled={busy}>
          {busy ? 'Auditing…' : 'Run audit'}
        </button>
      </form>
      {error && (
        <div className="mb-4">
          <ErrorState title="Audit" message={error} />
        </div>
      )}
      {items === null && <LoadingState label="Loading audits…" />}
      {current && (
        <div className="space-y-4">
          <div className={cardClass}>
            <p className="text-sm text-slate-500">
              {current.final_url ?? current.url} · {current.pages_sampled} pages sampled
            </p>
            <p className="text-4xl font-bold mt-2">
              {current.overall_score.toFixed(1)}
              <span className="text-lg text-slate-500">/10 overall</span>
            </p>
            <div className="grid grid-cols-2 md:grid-cols-5 gap-3 mt-4">
              {Object.entries(current.scores).map(([k, v]) => (
                <div key={k} className="border rounded-lg p-3">
                  <p className="text-xs uppercase text-slate-500">{k}</p>
                  <p className="text-xl font-semibold">{Number(v).toFixed(1)}</p>
                </div>
              ))}
            </div>
          </div>
          <div className={cardClass}>
            <h2 className="font-semibold mb-2">Top fixes</h2>
            <ol className="list-decimal ml-5 space-y-1 text-sm">
              {current.top_fixes.map((f, i) => (
                <li key={i}>{f}</li>
              ))}
            </ol>
          </div>
          <div className={cardClass}>
            <h2 className="font-semibold mb-2">Findings</h2>
            <ul className="space-y-3 text-sm">
              {current.findings.map((f, i) => (
                <li key={i}>
                  <strong>
                    [{f.severity}] {f.title}
                  </strong>{' '}
                  <span className="text-slate-500">({f.category})</span>
                  {f.evidence && <p className="text-slate-600 dark:text-slate-300">{f.evidence}</p>}
                  {f.fix && <p>Fix: {f.fix}</p>}
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
      {items && items.length > 0 && (
        <div className={`${cardClass} mt-6`}>
          <h2 className="font-semibold mb-2">History</h2>
          <ul className="text-sm space-y-1">
            {items.map((a) => (
              <li key={a.id}>
                <button className="underline" onClick={() => setCurrent(a)}>
                  {a.url}
                </button>{' '}
                — {a.overall_score.toFixed(1)}/10 · {new Date(a.created_at).toLocaleString()}
              </li>
            ))}
          </ul>
        </div>
      )}
      {items?.length === 0 && !current && (
        <EmptyState title="No audits yet" hint="Run your first website audit above." />
      )}
    </>
  );
}
