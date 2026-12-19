import { render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { apiClient } from '@/lib/api-client';

import { SettingsPanel } from './SettingsPanel';

vi.mock('@/lib/auth-context', () => ({
  useAuth: () => ({
    status: 'authed',
    user: { id: 'user-1', email: 'alex@example.com', first_name: 'Alex', organizations: [] },
    error: null,
    refresh: vi.fn(),
    logout: vi.fn(),
  }),
}));

vi.mock('@/lib/api-client', () => ({
  apiBaseUrl: '',
  apiClient: {
    getMyOrganizations: vi.fn(),
    listProviders: vi.fn(),
    searchStatus: vi.fn(),
    ragStatus: vi.fn(),
  },
}));

const mockApi = vi.mocked(apiClient);

describe('SettingsPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockApi.getMyOrganizations.mockResolvedValue({
      organizations: [{ id: 'org-1', name: "Alex's Org", slug: 'alex', role: 'owner' }],
    });
    mockApi.listProviders.mockResolvedValue([]);
    mockApi.searchStatus.mockResolvedValue({
      available: false,
      provider: null,
      reason: 'no search provider configured',
    });
    mockApi.ragStatus.mockResolvedValue({
      embedding_provider: 'local-hash',
      embedding_model: 'hash-384',
      embedding_is_dev_fallback: true,
      vector_storage: 'jsonb',
      pgvector_available: false,
      chunk_size_chars: 1000,
      chunk_overlap_chars: 100,
    });
  });

  it('shows profile, org, and honest unavailable provider states', async () => {
    render(<SettingsPanel />);
    expect(screen.getByText('alex@example.com')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText(/Alex's Org/)).toBeInTheDocument());
    expect(screen.getByText(/role: owner/)).toBeInTheDocument();
    expect(screen.getByText('No provider records')).toBeInTheDocument();
    expect(screen.getByText(/Unavailable: no search provider configured/)).toBeInTheDocument();
    expect(screen.getByText(/development fallback/)).toBeInTheDocument();
    expect(screen.getByText(/no API endpoint reporting the AI gateway/)).toBeInTheDocument();
  });

  it('shows per-section errors instead of failing the whole page', async () => {
    mockApi.listProviders.mockRejectedValue(new Error('providers down'));
    mockApi.searchStatus.mockRejectedValue(new Error('search down'));
    render(<SettingsPanel />);
    await waitFor(() =>
      expect(screen.getByText(/Provider catalog unavailable: providers down/)).toBeInTheDocument()
    );
    expect(screen.getByText(/Search status unavailable: search down/)).toBeInTheDocument();
    expect(screen.getByText('alex@example.com')).toBeInTheDocument();
  });
});
