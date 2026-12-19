import type {
  AgentRunResponse,
  HealthResponse,
  JobListParams,
  JobListResponse,
  LoginRequest,
  ReadinessResponse,
  RegistrationRequest,
} from '@omnexa/contracts';

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? '';

export const AUTH_STORAGE_KEYS = {
  ACCESS_TOKEN: 'omnexa_access_token',
  REFRESH_TOKEN: 'omnexa_refresh_token',
} as const;

export interface TokenPair {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
}

export interface UserSummary {
  id: string;
  email: string;
  first_name?: string | null;
  last_name?: string | null;
  organizations?: {
    id: string;
    name: string;
    slug: string;
    role?: string;
  }[];
}

export interface RegisterResponse {
  user: {
    id: string;
    email: string;
    first_name?: string | null;
    last_name?: string | null;
  };
  organization: {
    id: string;
    name: string;
    slug: string;
  };
  tokens: TokenPair;
}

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

function getStoredAccessToken(): string | null {
  if (typeof window === 'undefined') return null;
  try {
    return sessionStorage.getItem(AUTH_STORAGE_KEYS.ACCESS_TOKEN);
  } catch {
    return null;
  }
}

function setStoredTokens(tokens: TokenPair): void {
  if (typeof window === 'undefined') return;
  try {
    sessionStorage.setItem(AUTH_STORAGE_KEYS.ACCESS_TOKEN, tokens.access_token);
    sessionStorage.setItem(AUTH_STORAGE_KEYS.REFRESH_TOKEN, tokens.refresh_token);
  } catch {
    // Ignore storage errors in restricted contexts
  }
}

function clearStoredTokens(): void {
  if (typeof window === 'undefined') return;
  try {
    sessionStorage.removeItem(AUTH_STORAGE_KEYS.ACCESS_TOKEN);
    sessionStorage.removeItem(AUTH_STORAGE_KEYS.REFRESH_TOKEN);
  } catch {
    // Ignore storage errors in restricted contexts
  }
}

async function fetchJson<T>(url: string, options?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(options?.headers as Record<string, string>),
  };

  const token = getStoredAccessToken();
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  const response = await fetch(url, {
    ...options,
    headers,
  });

  if (!response.ok) {
    if (response.status === 401) {
      clearStoredTokens();
    }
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
  getStoredAccessToken,
  setStoredTokens,
  clearStoredTokens,

  async login(payload: LoginRequest): Promise<TokenPair> {
    const tokens = await fetchJson<TokenPair>(`${API_BASE}/api/v1/auth/login`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    setStoredTokens(tokens);
    return tokens;
  },

  async register(payload: RegistrationRequest): Promise<RegisterResponse> {
    const data = await fetchJson<RegisterResponse>(`${API_BASE}/api/v1/auth/register`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    if (data?.tokens) {
      setStoredTokens(data.tokens);
    }
    return data;
  },

  async logout(): Promise<void> {
    try {
      await fetchJson<{ message: string }>(`${API_BASE}/api/v1/auth/logout`, {
        method: 'POST',
      });
    } finally {
      clearStoredTokens();
    }
  },

  async getMe(): Promise<UserSummary> {
    return fetchJson<UserSummary>(`${API_BASE}/api/v1/auth/me`);
  },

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

  async getAgentRuns(): Promise<AgentRunResponse[]> {
    return fetchJson<AgentRunResponse[]>(`${API_BASE}/api/v1/agents/runs`);
  },
};

export { ApiError };
