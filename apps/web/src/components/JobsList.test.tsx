import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { JobListResponse, JobResponse } from '@omnexa/contracts';

import { JobsList } from '@/components/JobsList';
import type * as ApiClientModule from '@/lib/api-client';
import { ApiError, apiClient } from '@/lib/api-client';

vi.mock('@/lib/api-client', async () => {
  const actual = await vi.importActual<typeof ApiClientModule>('@/lib/api-client');
  return {
    ...actual,
    apiClient: {
      getJobs: vi.fn(),
      getStoredAccessToken: vi.fn(),
    },
  };
});

const mockApiClient = vi.mocked(apiClient);

type JobSummary = JobResponse;

const createMockJob = (overrides: Partial<JobSummary> = {}): JobSummary => ({
  id: '018f...',
  type: 'crawl',
  status: 'completed',
  created_at: '2024-01-15T10:00:00Z',
  updated_at: '2024-01-15T10:05:00Z',
  progress: 100,
  organization_id: '00000000-0000-0000-0000-000000000000',
  ...overrides,
  payload: overrides.payload ?? {},
});

describe('JobsList', () => {
  const mockJobsResponse: JobListResponse = {
    items: [
      createMockJob({ id: '018f...', type: 'crawl', status: 'completed', progress: 100 }),
      createMockJob({ id: '019a...', type: 'embedding', status: 'running', progress: 45 }),
      createMockJob({ id: '019b...', type: 'analysis', status: 'failed', progress: 0 }),
    ],
    next_cursor: 'next-cursor',
    has_more: true,
  };

  beforeEach(() => {
    vi.clearAllMocks();
    mockApiClient.getJobs.mockResolvedValue(mockJobsResponse);
  });

  it('renders loading state initially', () => {
    mockApiClient.getJobs.mockImplementation(() => new Promise<never>(() => undefined));

    render(<JobsList />);

    expect(screen.queryByText(/no jobs found/i)).not.toBeInTheDocument();
  });

  it('displays jobs when loaded', async () => {
    render(<JobsList />);

    await waitFor(() => {
      expect(screen.getByText('crawl')).toBeInTheDocument();
      expect(screen.getByText('embedding')).toBeInTheDocument();
      expect(screen.getByText('analysis')).toBeInTheDocument();
    });

    expect(screen.getByText('completed')).toBeInTheDocument();
    expect(screen.getByText('running')).toBeInTheDocument();
    expect(screen.getByText('failed')).toBeInTheDocument();
  });

  it('displays progress bars for jobs with progress', async () => {
    render(<JobsList />);

    await waitFor(() => {
      const progressBars = screen.getAllByRole('progressbar');
      expect(progressBars).toHaveLength(3);
    });
  });

  it('shows load more button when has_more is true', async () => {
    render(<JobsList />);

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /load more/i })).toBeInTheDocument();
    });
  });

  it('hides load more button when has_more is false', async () => {
    mockApiClient.getJobs.mockResolvedValue({
      ...mockJobsResponse,
      has_more: false,
      next_cursor: null,
    });

    render(<JobsList />);

    await waitFor(() => {
      expect(screen.queryByRole('button', { name: /load more/i })).not.toBeInTheDocument();
    });
  });

  it('displays error state on failure', async () => {
    mockApiClient.getJobs.mockRejectedValue(new Error('Network error'));

    render(<JobsList />);

    await waitFor(() => {
      expect(screen.getByText(/failed to load jobs/i)).toBeInTheDocument();
    });

    expect(screen.getByRole('button', { name: /retry/i })).toBeInTheDocument();
  });

  it('calls onUnauthorized callback on 401 ApiError', async () => {
    const onUnauthorized = vi.fn();
    mockApiClient.getJobs.mockRejectedValue(new ApiError('Unauthorized', 401));

    render(<JobsList onUnauthorized={onUnauthorized} />);

    await waitFor(() => {
      expect(onUnauthorized).toHaveBeenCalledTimes(1);
    });
  });

  it('shows empty state when no jobs', async () => {
    mockApiClient.getJobs.mockResolvedValue({
      items: [],
      next_cursor: null,
      has_more: false,
    });

    render(<JobsList />);

    await waitFor(() => {
      expect(screen.getByText(/no jobs found/i)).toBeInTheDocument();
    });
  });

  it('formats dates correctly', async () => {
    render(<JobsList />);

    await waitFor(() => {
      const createdCells = screen.getAllByText(
        /1\/15\/2024|15\/1\/2024|15\.1\.2024|15-1-2024|Jan 15|2024/
      );
      expect(createdCells.length).toBeGreaterThan(0);
    });
  });

  it('appends the next page instead of replacing, de-duplicated by id', async () => {
    mockApiClient.getJobs.mockResolvedValueOnce(mockJobsResponse).mockResolvedValueOnce({
      items: [
        createMockJob({ id: '019b...', type: 'analysis', status: 'failed', progress: 0 }),
        createMockJob({ id: '020c...', type: 'seo', status: 'queued', progress: 0 }),
      ],
      next_cursor: null,
      has_more: false,
    });
    render(<JobsList />);
    await waitFor(() => expect(screen.getByText('crawl')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /load more/i }));
    await waitFor(() => expect(screen.getByText('seo')).toBeInTheDocument());
    // First page rows are still there; the overlapping job appears once.
    expect(screen.getByText('crawl')).toBeInTheDocument();
    expect(screen.getAllByText('analysis')).toHaveLength(1);
    expect(mockApiClient.getJobs).toHaveBeenLastCalledWith({
      cursor: 'next-cursor',
      limit: 20,
    });
    expect(screen.queryByRole('button', { name: /load more/i })).not.toBeInTheDocument();
  });
});
