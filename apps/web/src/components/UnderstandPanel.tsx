'use client';
import { useCallback, useEffect, useState } from 'react';

import {
  ErrorState,
  LoadingState,
  PageHeader,
  cardClass,
  errorMessage,
  inputClass,
  labelClass,
  primaryButtonClass,
  secondaryButtonClass,
} from '@/components/ui';
import { apiClient, type ClientBrainState, type CreatorItem } from '@/lib/api-client';

const FIELDS: [string, string][] = [
  ['name', 'Business / creator name'],
  ['niche', 'Niche'],
  ['audience', 'Audience'],
  ['offer', 'Offer / content type'],
  ['language', 'Language'],
  ['goals', 'Goals'],
  ['website', 'Website'],
  ['instagram_handle', 'Instagram handle'],
  ['constraints', 'Constraints / avoid'],
];
const CREATOR_FIELDS: [string, string][] = [
  ['content_type', 'What content do you post?'],
  ['posting_capacity', 'Posts per week you can make'],
  ['face_on_camera', 'Face / family on camera?'],
  ['liked_creators', 'Creators you like'],
  ['avoid_topics', 'Topics to avoid'],
];

export function UnderstandPanel() {
  const [state, setState] = useState<ClientBrainState | null>(null);
  const [form, setForm] = useState<Record<string, string>>({ client_type: 'instagram_creator' });
  const [creator, setCreator] = useState<Record<string, string>>({});
  const [confirmed, setConfirmed] = useState(false);
  const [items, setItems] = useState<CreatorItem[]>([]);
  const [exportText, setExportText] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [metrics, setMetrics] = useState({
    views: '',
    likes: '',
    comments: '',
    saves: '',
    shares: '',
    note: '',
  });

  const loadItems = useCallback(async () => {
    try {
      setItems((await apiClient.listCreatorItems()).items);
    } catch {
      /* items optional */
    }
  }, []);
  const load = useCallback(async () => {
    try {
      const s = await apiClient.getClientBrain();
      setState(s);
      if (s.profile) {
        const p = s.profile;
        const f: Record<string, string> = {};
        for (const [k] of FIELDS) f[k] = typeof p[k] === 'string' ? p[k] : '';
        f.client_type = typeof p.client_type === 'string' ? p.client_type : 'business';
        setForm(f);
        setConfirmed(Boolean(p.confirmed));
        const c = (p.creator ?? {}) as Record<string, unknown>;
        const cf: Record<string, string> = {};
        for (const [k] of CREATOR_FIELDS) {
          const v: unknown = c[k] ?? p[k];
          cf[k] = typeof v === 'string' ? v : '';
        }
        setCreator(cf);
      }
      await loadItems();
    } catch (e) {
      setError(errorMessage(e, 'Failed to load Client Brain'));
    }
  }, [loadItems]);
  useEffect(() => {
    void load();
  }, [load]);

  const act = async (key: string, fn: () => Promise<void>) => {
    setBusy(key);
    setError(null);
    setNotice(null);
    try {
      await fn();
    } catch (e) {
      setError(errorMessage(e, 'Action failed'));
    } finally {
      setBusy(null);
    }
  };
  const save = (e: React.FormEvent) => {
    e.preventDefault();
    void act('save', async () => {
      const s = await apiClient.saveClientBrain({ ...form, confirmed, creator });
      setState(s);
      setNotice(`Saved. Understanding ${s.completeness}% — gate: ${s.gate}.`);
    });
  };

  if (!state && !error) return <LoadingState label="Loading Client Brain…" />;
  return (
    <>
      <PageHeader
        title="Understand Me"
        description="OMNEXA first learns who you are, what you do, who it is for and what result you want. No strategy or content from a blank prompt."
      />
      {state && (
        <div className={`${cardClass} mb-6`} role="status">
          <p className="text-2xl font-bold">{state.completeness}% understood</p>
          <p className="text-sm mt-1">
            Gate: <strong>{state.gate}</strong> · 0–39 discovery only · 40–69 draft ideas · 70–89
            strategy with approval · 90+ fuller planning
          </p>
          {state.missing.length > 0 && (
            <p className="text-sm mt-2">Still missing: {state.missing.join(', ')}</p>
          )}
        </div>
      )}
      {notice && (
        <p role="status" className="mb-4 text-sm text-green-700 dark:text-green-400">
          {notice}
        </p>
      )}
      {error && (
        <div className="mb-4">
          <ErrorState title="Understand" message={error} />
        </div>
      )}
      <form onSubmit={save} className={`${cardClass} mb-6 space-y-3`}>
        <div>
          <label className={labelClass} htmlFor="client_type">
            Client type
          </label>
          <select
            id="client_type"
            className={inputClass}
            value={form.client_type}
            onChange={(e) => setForm({ ...form, client_type: e.target.value })}
          >
            <option value="instagram_creator">Instagram creator</option>
            <option value="business">Business</option>
            <option value="other">Other</option>
          </select>
        </div>
        {FIELDS.map(([k, label]) => (
          <div key={k}>
            <label className={labelClass} htmlFor={k}>
              {label}
            </label>
            <input
              id={k}
              className={inputClass}
              value={form[k] ?? ''}
              onChange={(e) => setForm({ ...form, [k]: e.target.value })}
            />
          </div>
        ))}
        {form.client_type === 'instagram_creator' &&
          CREATOR_FIELDS.map(([k, label]) => (
            <div key={k}>
              <label className={labelClass} htmlFor={k}>
                {label}
              </label>
              <input
                id={k}
                className={inputClass}
                value={creator[k] ?? ''}
                onChange={(e) => setCreator({ ...creator, [k]: e.target.value })}
              />
            </div>
          ))}
        <label className="flex gap-2 items-center text-sm">
          <input
            type="checkbox"
            checked={confirmed}
            onChange={(e) => setConfirmed(e.target.checked)}
          />{' '}
          Yes, OMNEXA understands me — these facts are confirmed
        </label>
        <button className={primaryButtonClass} disabled={busy === 'save'}>
          Save Client Brain
        </button>
      </form>
      <div className={`${cardClass} mb-6 space-y-3`}>
        <h2 className="font-semibold">Creator strategy & calendar</h2>
        <div className="flex flex-wrap gap-2">
          <button
            className={primaryButtonClass}
            disabled={!!busy}
            onClick={() =>
              void act('strategy', async () => {
                await apiClient.creatorStrategy();
                await loadItems();
                setNotice('Strategy draft created for approval.');
              })
            }
          >
            Generate strategy
          </button>
          <button
            className={secondaryButtonClass}
            disabled={!!busy}
            onClick={() =>
              void act('cal7', async () => {
                await apiClient.creatorCalendar(7);
                await loadItems();
                setNotice('7-day calendar draft created.');
              })
            }
          >
            7-day calendar
          </button>
          <button
            className={secondaryButtonClass}
            disabled={!!busy}
            onClick={() =>
              void act('cal30', async () => {
                await apiClient.creatorCalendar(30);
                await loadItems();
                setNotice('30-day calendar draft created.');
              })
            }
          >
            30-day calendar
          </button>
          <button
            className={secondaryButtonClass}
            disabled={!!busy}
            onClick={() =>
              void act('export', async () => {
                setExportText((await apiClient.creatorExport()).text);
              })
            }
          >
            Export pack
          </button>
        </div>
        {exportText && (
          <textarea
            className={inputClass}
            rows={10}
            readOnly
            value={exportText}
            aria-label="Export pack"
          />
        )}
        <ul className="space-y-3 text-sm">
          {items.map((it) => (
            <li key={it.id} className="border rounded-lg p-3">
              <strong>
                {it.kind}: {it.title}
              </strong>{' '}
              <span className="text-slate-500">
                ({it.status}
                {it.scheduled_date ? ` · ${it.scheduled_date}` : ''})
              </span>
              <p className="whitespace-pre-wrap mt-1">
                {typeof it.body === 'string' ? it.body : JSON.stringify(it.body ?? '', null, 2)}
              </p>
              <div className="flex gap-2 mt-2">
                <button
                  className={secondaryButtonClass}
                  onClick={() =>
                    void act(it.id, async () => {
                      await apiClient.updateCreatorItem(it.id, { status: 'approved' });
                      await loadItems();
                    })
                  }
                >
                  Approve
                </button>
                <button
                  className={secondaryButtonClass}
                  onClick={() =>
                    void act(it.id, async () => {
                      await apiClient.updateCreatorItem(it.id, { status: 'rejected' });
                      await loadItems();
                    })
                  }
                >
                  Reject
                </button>
                <button
                  className={secondaryButtonClass}
                  onClick={() =>
                    void act(`pub-${it.id}`, async () => {
                      await apiClient.creatorPublish(it.id);
                    })
                  }
                >
                  Publish to Instagram
                </button>
              </div>
            </li>
          ))}
        </ul>
        <p className="text-sm text-slate-500">
          Instagram publishing needs Meta OAuth + app review. Until connected, Publish returns an
          honest blocked state — nothing is faked.
        </p>
      </div>
      <form
        className={`${cardClass} space-y-3`}
        onSubmit={(e) => {
          e.preventDefault();
          void act('metrics', async () => {
            await apiClient.creatorMetrics({
              views: Number(metrics.views || 0),
              likes: Number(metrics.likes || 0),
              comments: Number(metrics.comments || 0),
              saves: Number(metrics.saves || 0),
              shares: Number(metrics.shares || 0),
              note: metrics.note,
            });
            await loadItems();
            setNotice('Metrics saved — learning recorded in Client Brain.');
          });
        }}
      >
        <h2 className="font-semibold">Measure & learn (manual metrics)</h2>
        <div className="grid grid-cols-2 md:grid-cols-5 gap-2">
          {(['views', 'likes', 'comments', 'saves', 'shares'] as const).map((k) => (
            <div key={k}>
              <label className={labelClass} htmlFor={`m-${k}`}>
                {k}
              </label>
              <input
                id={`m-${k}`}
                type="number"
                min="0"
                className={inputClass}
                value={metrics[k]}
                onChange={(e) => setMetrics({ ...metrics, [k]: e.target.value })}
              />
            </div>
          ))}
        </div>
        <div>
          <label className={labelClass} htmlFor="m-note">
            What did you learn?
          </label>
          <input
            id="m-note"
            className={inputClass}
            value={metrics.note}
            onChange={(e) => setMetrics({ ...metrics, note: e.target.value })}
          />
        </div>
        <button className={primaryButtonClass} disabled={busy === 'metrics'}>
          Save metrics & learning
        </button>
      </form>
    </>
  );
}
