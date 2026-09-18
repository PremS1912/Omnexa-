import type {
  HealthResponse,
  JobListParams,
  JobListResponse,
  ReadinessResponse,
} from '@omnexa/contracts';

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000';

class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public code?: string,
    public details?: unknown
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

async function fetchJson<T>(url: string, options?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...options?.headers,
    },
  });

  if (!response.ok) {
    let errorData: { detail?: string; code?: string } = {};
    try {
      errorData = (await response.json()) as { detail?: string; code?: string };
    } catch {
      // Ignore JSON parse errors
    }
    throw new ApiError(
      errorData.detail ?? `HTTP ${response.status}: ${response.statusText}`,
      response.status,
      errorData.code
    );
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

export const apiClient = {
  async getHealth(): Promise<HealthResponse> {
    return fetchJson<HealthResponse>(`${API_BASE}/healthz`);
  },

  async getReadiness(): Promise<ReadinessResponse> {
    return fetchJson<ReadinessResponse>(`${API_BASE}/readyz`);
  },

  async getJobs(params: JobListParams = {}): Promise<JobListResponse> {
    const searchParams = new URLSearchParams();
    if (params?.cursor) searchParams.set('cursor', params.cursor);
    if (params?.limit !== undefined && params.limit !== null)
      searchParams.set('limit', params.limit.toString());
    if (params?.status) searchParams.set('status', params.status);
    if (params?.type) searchParams.set('type', params.type);

    const queryString = searchParams.toString();
    const url = `${API_BASE}/api/v1/jobs${queryString ? `?${queryString}` : ''}`;
    return fetchJson<JobListResponse>(url);
  },
};

export { ApiError };
