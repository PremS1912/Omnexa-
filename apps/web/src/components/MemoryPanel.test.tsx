import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { MemoryResponse } from '@omnexa/contracts';

import { apiClient } from '@/lib/api-client';

import { MemoryPanel } from './MemoryPanel';

vi.mock('@/lib/api-client', () => ({
  apiClient: {
    listMemory: vi.fn(),
    searchMemory: vi.fn(),
    createMemory: vi.fn(),
    deleteMemory: vi.fn(),
  },
}));

const mockApi = vi.mocked(apiClient);
const now = '2026-12-19T00:00:00Z';

const record: MemoryResponse = {
  id: 'mem-1',
  organization_id: 'org-1',
  user_id: 'user-1',
  kind: 'fact',
  content: 'Launch target is March.',
  source: 'explicit_user',
  confidence: 1,
  metadata_json: {},
  created_at: now,
  updated_at: now,
};

describe('MemoryPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockApi.listMemory.mockResolvedValue({ items: [record], total: 1, limit: 100, offset: 0 });
  });

  it('lists memory records with kind and source', async () => {
    render(<MemoryPanel />);
    await waitFor(() => expect(screen.getByText('Launch target is March.')).toBeInTheDocument());
    expect(screen.getAllByText('fact').length).toBeGreaterThan(1);
    expect(screen.getByText(/source: explicit_user/)).toBeInTheDocument();
  });

  it('shows empty state, creates, searches and deletes', async () => {
    mockApi.listMemory.mockResolvedValue({ items: [], total: 0, limit: 100, offset: 0 });
    mockApi.createMemory.mockResolvedValue(record);
    mockApi.searchMemory.mockResolvedValue({
      items: [record],
      scores: [2],
      total: 1,
      query: 'launch',
    });
    mockApi.deleteMemory.mockResolvedValue(undefined);
    render(<MemoryPanel />);
    await waitFor(() => expect(screen.getByText('No memory records yet')).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText('Content'), {
      target: { value: 'Launch target is March.' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Save memory' }));
    await waitFor(() =>
      expect(mockApi.createMemory).toHaveBeenCalledWith({
        content: 'Launch target is March.',
        kind: 'fact',
        source: 'explicit_user',
      })
    );

    fireEvent.change(screen.getByLabelText(/Search memory/), { target: { value: 'launch' } });
    fireEvent.click(screen.getByRole('button', { name: 'Search' }));
    await waitFor(() => expect(screen.getByText('Launch target is March.')).toBeInTheDocument());
    expect(mockApi.searchMemory).toHaveBeenCalledWith('launch');

    fireEvent.click(screen.getByRole('button', { name: /Delete memory: Launch target is March/ }));
    expect(mockApi.deleteMemory).not.toHaveBeenCalled();
    fireEvent.click(
      screen.getByRole('button', { name: /Confirm delete memory: Launch target is March/ })
    );
    await waitFor(() => expect(mockApi.deleteMemory).toHaveBeenCalledWith('mem-1'));
  });

  it('shows load errors with retry', async () => {
    mockApi.listMemory.mockRejectedValue(new Error('api down'));
    render(<MemoryPanel />);
    await waitFor(() => expect(screen.getByText(/api down/)).toBeInTheDocument());
    expect(screen.getByRole('button', { name: 'Retry loading memory' })).toBeInTheDocument();
  });
});
