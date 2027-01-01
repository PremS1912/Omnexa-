'use client';
import { useCallback, useEffect, useState } from 'react';

import {
  ErrorState,
  LoadingState,
  PageHeader,
  cardClass,
  errorMessage,
  primaryButtonClass,
} from '@/components/ui';
import { apiClient, type BillingState } from '@/lib/api-client';

export function BillingPanel() {
  const [data, setData] = useState<BillingState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    try {
      setData(await apiClient.getBilling());
    } catch (e) {
      setError(errorMessage(e, 'Failed to load billing'));
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load]);
  const upgrade = async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await apiClient.billingCheckout();
      window.location.href = r.checkout_url;
    } catch (e) {
      setError(errorMessage(e, 'Checkout unavailable'));
    } finally {
      setBusy(false);
    }
  };
  if (!data && !error) return <LoadingState label="Loading billing…" />;
  return (
    <>
      <PageHeader
        title="Billing"
        description="Your plan and usage. Upgrades go through Stripe Checkout when configured — no charge is made inside OMNEXA."
      />
      {error && (
        <div className="mb-4">
          <ErrorState title="Billing" message={error} />
        </div>
      )}
      {data && (
        <div className="space-y-4">
          <div className={cardClass}>
            <p className="text-sm text-slate-500">Current plan</p>
            <p className="text-2xl font-bold capitalize">
              {data.plan}{' '}
              <span className="text-sm font-normal text-slate-500">({data.status})</span>
            </p>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mt-4">
              {Object.entries(data.usage).map(([k, v]) => (
                <div key={k} className="border rounded-lg p-3">
                  <p className="text-xs uppercase text-slate-500">{k}</p>
                  <p className="text-xl font-semibold">{v}</p>
                </div>
              ))}
            </div>
          </div>
          <div className="grid md:grid-cols-2 gap-4">
            {data.plans.map((p) => (
              <div key={p.id} className={cardClass}>
                <h2 className="font-semibold">{p.name}</h2>
                <p className="text-xl font-bold my-2">{p.price_label}</p>
                <ul className="text-sm list-disc ml-5 space-y-1">
                  {p.features.map((f) => (
                    <li key={f}>{f}</li>
                  ))}
                </ul>
                {p.id === 'pro' && data.plan !== 'pro' && (
                  <div className="mt-4">
                    <button
                      className={primaryButtonClass}
                      disabled={busy}
                      onClick={() => void upgrade()}
                    >
                      {busy ? 'Opening checkout…' : 'Upgrade to Pro'}
                    </button>
                    {!data.stripe_configured && (
                      <p className="text-sm mt-2 text-amber-700 dark:text-amber-400">
                        Stripe not configured yet. Owner must set: {data.missing_env.join(', ')}.
                      </p>
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </>
  );
}
