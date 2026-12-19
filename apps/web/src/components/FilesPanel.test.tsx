import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { StoredFileResponse } from '@omnexa/contracts';

import { apiClient } from '@/lib/api-client';

import { FilesPanel } from './FilesPanel';

vi.mock('@/lib/api-client', () => ({
  apiClient: {
    listFiles: vi.fn(),
    ragStatus: vi.fn(),
    uploadFile: vi.fn(),
    indexFile: vi.fn(),
    deleteFile: vi.fn(),
    ragRetrieve: vi.fn(),
  },
}));

const mockApi = vi.mocked(apiClient);
const now = '2026-12-19T00:00:00Z';

const file: StoredFileResponse = {
  id: 'file-1',
  organization_id: 'org-1',
  filename: 'pricing.txt',
  content_type: 'text/plain',
  extension: 'txt',
  size_bytes: 2048,
  sha256: 'abc',
  storage_backend: 'local',
  status: 'stored',
  extraction_status: 'extracted',
  chunk_count: 3,
  indexed_at: now,
  created_at: now,
  updated_at: now,
};

describe('FilesPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockApi.listFiles.mockResolvedValue([file]);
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

  it('shows files and honest RAG status (dev fallback, no pgvector)', async () => {
    render(<FilesPanel />);
    await waitFor(() => expect(screen.getByText('pricing.txt')).toBeInTheDocument());
    expect(screen.getByText(/development fallback embeddings/)).toBeInTheDocument();
    expect(screen.getByText(/pgvector not available/)).toBeInTheDocument();
  });

  it('shows empty state and RAG-unavailable state', async () => {
    mockApi.listFiles.mockResolvedValue([]);
    mockApi.ragStatus.mockRejectedValue(new Error('down'));
    render(<FilesPanel />);
    await waitFor(() => expect(screen.getByText('No files yet')).toBeInTheDocument());
    expect(screen.getByText(/RAG status unavailable: down/)).toBeInTheDocument();
  });

  it('queries RAG and renders citations', async () => {
    mockApi.ragRetrieve.mockResolvedValue({
      query: 'price',
      embedding_model: 'hash-384',
      embedding_is_dev_fallback: true,
      results: [
        {
          score: 0.912,
          text: 'The plan costs ten dollars.',
          citation: {
            file_id: 'file-1',
            filename: 'pricing.txt',
            chunk_id: 'chunk-1',
            chunk_index: 2,
            char_start: 100,
            char_end: 180,
          },
        },
      ],
    });
    render(<FilesPanel />);
    await waitFor(() => expect(screen.getByText('pricing.txt')).toBeInTheDocument());
    fireEvent.change(screen.getByLabelText('Question or keywords'), {
      target: { value: 'price' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Search' }));
    await waitFor(() =>
      expect(screen.getByText('The plan costs ten dollars.')).toBeInTheDocument()
    );
    expect(mockApi.ragRetrieve).toHaveBeenCalledWith({ query: 'price', top_k: 5 });
    expect(screen.getByText(/Source: pricing\.txt, chunk 2 \(chars 100–180\)/)).toBeInTheDocument();
  });

  it('indexes and deletes a file through the API', async () => {
    mockApi.indexFile.mockResolvedValue({
      file_id: 'file-1',
      filename: 'pricing.txt',
      status: 'indexed',
      chunk_count: 3,
      embedding_model: 'hash-384',
      embedding_is_dev_fallback: true,
      indexed_at: now,
    });
    mockApi.deleteFile.mockResolvedValue(undefined);
    render(<FilesPanel />);
    await waitFor(() => expect(screen.getByText('pricing.txt')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: 'Re-index file pricing.txt' }));
    await waitFor(() => expect(mockApi.indexFile).toHaveBeenCalledWith('file-1'));
    // Delete needs an explicit confirm step.
    fireEvent.click(screen.getByRole('button', { name: 'Delete file pricing.txt' }));
    expect(mockApi.deleteFile).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Confirm delete file pricing.txt' }));
    await waitFor(() => expect(mockApi.deleteFile).toHaveBeenCalledWith('file-1'));
  });

  it('rejects unsupported or oversized uploads before sending', async () => {
    render(<FilesPanel />);
    await waitFor(() => expect(screen.getByText('pricing.txt')).toBeInTheDocument());
    const input = screen.getByLabelText(/File \(txt, md, csv, json, pdf, docx/);
    expect(input).toHaveAttribute('accept', '.txt,.md,.csv,.json,.pdf,.docx');
    fireEvent.change(input, {
      target: { files: [new File(['x'], 'evil.exe', { type: 'application/octet-stream' })] },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Upload' }));
    await waitFor(() => expect(screen.getByText(/Unsupported file type/)).toBeInTheDocument());
    expect(mockApi.uploadFile).not.toHaveBeenCalled();
  });
});
