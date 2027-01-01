import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { apiClient } from '@/lib/api-client';

import { AuditPanel } from './AuditPanel';
import { BillingPanel } from './BillingPanel';
import { UnderstandPanel } from './UnderstandPanel';

vi.mock('@/lib/api-client', () => ({
  apiClient: {
    listAudits: vi.fn(),
    createAudit: vi.fn(),
    getBilling: vi.fn(),
    billingCheckout: vi.fn(),
    getClientBrain: vi.fn(),
    saveClientBrain: vi.fn(),
    listCreatorItems: vi.fn(),
    creatorStrategy: vi.fn(),
    creatorCalendar: vi.fn(),
    updateCreatorItem: vi.fn(),
    creatorExport: vi.fn(),
    creatorMetrics: vi.fn(),
    creatorPublish: vi.fn(),
  },
}));
const mockApi = vi.mocked(apiClient) as unknown as Record<
  'listAudits' | 'createAudit' | 'getBilling' | 'getClientBrain' | 'listCreatorItems',
  ReturnType<typeof vi.fn>
>;

describe('new panels', () => {
  beforeEach(() => vi.clearAllMocks());

  it('audit: runs and shows score', async () => {
    const report = {
      id: 'a1',
      url: 'https://example.com',
      final_url: 'https://example.com/',
      status: 'complete',
      overall_score: 8.6,
      scores: { seo: 7, trust: 8.5 },
      findings: [
        {
          category: 'seo',
          severity: 'high',
          title: 'No sitemap',
          evidence: '404',
          fix: 'Add sitemap',
        },
      ],
      top_fixes: ['Add sitemap'],
      pages_sampled: 3,
      created_at: '2027-01-01T00:00:00Z',
    };
    mockApi.listAudits.mockResolvedValue({ items: [] });
    mockApi.createAudit.mockResolvedValue(report);
    render(<AuditPanel />);
    fireEvent.change(screen.getByLabelText('Website URL'), {
      target: { value: 'https://example.com' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Run audit' }));
    await waitFor(() => expect(screen.getByText(/8\.6/)).toBeInTheDocument());
    expect(screen.getAllByText(/Add sitemap/).length).toBeGreaterThan(0);
  });

  it('billing: shows plan, usage and stripe missing env', async () => {
    mockApi.getBilling.mockResolvedValue({
      plan: 'free',
      status: 'active',
      stripe_configured: false,
      missing_env: ['STRIPE_SECRET_KEY'],
      plans: [
        { id: 'free', name: 'Free', price_label: '₹0', features: ['Chat'] },
        { id: 'pro', name: 'Pro', price_label: '₹999/mo', features: ['Audits'] },
      ],
      usage: { conversations: 5, audits: 1 },
    });
    render(<BillingPanel />);
    await waitFor(() => expect(screen.getByText(/STRIPE_SECRET_KEY/)).toBeInTheDocument());
    expect(screen.getByText('conversations')).toBeInTheDocument();
  });

  it('understand: shows completeness gate and missing', async () => {
    mockApi.getClientBrain.mockResolvedValue({
      profile: null,
      completeness: 20,
      gate: 'discovery',
      missing: ['niche', 'audience'],
    });
    mockApi.listCreatorItems.mockResolvedValue({ items: [] });
    render(<UnderstandPanel />);
    await waitFor(() => expect(screen.getByText(/20% understood/)).toBeInTheDocument());
    expect(screen.getByText(/Still missing: niche, audience/)).toBeInTheDocument();
  });
});
