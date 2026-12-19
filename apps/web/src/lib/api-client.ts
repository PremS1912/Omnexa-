import type {
  AgentDefinitionCreate,
  AgentDefinitionResponse,
  AgentRunCreate,
  AgentRunResponse,
  AgentStepResponse,
  ConversationCreate,
  ConversationListResponse,
  ConversationResponse,
  DelegationResponse,
  HealthResponse,
  IndexFileResponse,
  JobListParams,
  JobListResponse,
  LoginRequest,
  MemoryCreateRequest,
  MemoryKind,
  MemoryListResponse,
  MemoryResponse,
  MemorySearchResponse,
  MessageCreate,
  MessageListResponse,
  MessageResponse,
  ProviderResponse,
  RagStatusResponse,
  ReadinessResponse,
  RegistrationRequest,
  RetrieveRequest,
  RetrieveResponse,
  SearchStatusResponse,
  StoredFileResponse,
} from '@omnexa/contracts';

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? '';

/** Base URL for API calls; empty means same-origin (Next rewrite proxy). */
export const apiBaseUrl = API_BASE;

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

export interface OrganizationSummary {
  id: string;
  name: string;
  slug: string;
  role?: string;
}

/**
 * Backend error bodies are not uniform: `detail` may be a string, a
 * `{ code, message }` object (e.g. gateway 503s), or a 422 list.
 */
async function parseApiError(response: Response): Promise<ApiError> {
  let message = `HTTP ${response.status}: ${response.statusText}`;
  let code: string | undefined;
  try {
    const data = (await response.json()) as {
      detail?: unknown;
      code?: string;
      message?: string;
    };
    code = data.code;
    if (typeof data.detail === 'string') {
      message = data.detail;
    } else if (data.detail && typeof data.detail === 'object' && !Array.isArray(data.detail)) {
      const detail = data.detail as { code?: string; message?: string };
      code = detail.code ?? code;
      if (detail.message) message = detail.message;
    } else if (Array.isArray(data.detail) && data.detail.length > 0) {
      const first = data.detail[0] as { msg?: string };
      if (first.msg) message = first.msg;
    } else if (data.message) {
      message = data.message;
    }
  } catch {
    // Ignore JSON parse errors; keep the HTTP status message.
  }
  return new ApiError(message, response.status, code);
}

async function fetchJson<T>(url: string, options?: RequestInit): Promise<T> {
  const isFormData = typeof FormData !== 'undefined' && options?.body instanceof FormData;
  const headers: Record<string, string> = {
    // FormData must set its own multipart Content-Type (with boundary).
    ...(isFormData ? {} : { 'Content-Type': 'application/json' }),
    ...(options?.headers as Record<string, string>),
  };

  // An explicit Authorization header (e.g. logout's refresh token)
  // wins over the stored access token.
  const token = getStoredAccessToken();
  if (token && !headers.Authorization) {
    headers.Authorization = `Bearer ${token}`;
  }

  const response = await fetch(url, {
    // Send the httpOnly refresh cookie (set by the API on
    // register/login/refresh) on same-origin calls via the rewrite.
    credentials: 'same-origin',
    ...options,
    headers,
  });

  if (!response.ok) {
    if (response.status === 401) {
      clearStoredTokens();
    }
    throw await parseApiError(response);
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
    // The API revokes a *refresh* token: send the stored refresh token
    // as Bearer (the httpOnly cookie is also sent via credentials and
    // is the fallback when no stored token exists). Sending the access
    // token here returned 401 and left the UI stuck on the dashboard.
    // A server/network failure must not trap the user in a session:
    // always clear local tokens and resolve; the caller redirects.
    const refreshToken =
      typeof window === 'undefined'
        ? null
        : (() => {
            try {
              return sessionStorage.getItem(AUTH_STORAGE_KEYS.REFRESH_TOKEN);
            } catch {
              return null;
            }
          })();
    try {
      await fetchJson<{ message: string }>(`${API_BASE}/api/v1/auth/logout`, {
        method: 'POST',
        headers: refreshToken ? { Authorization: `Bearer ${refreshToken}` } : {},
      });
    } catch {
      // Session is cleared locally below regardless of server outcome.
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

  async getAgentRuns(limit = 50): Promise<AgentRunResponse[]> {
    return fetchJson<AgentRunResponse[]>(`${API_BASE}/api/v1/agents/runs?limit=${limit}`);
  },

  async getMyOrganizations(): Promise<{ organizations: OrganizationSummary[] }> {
    return fetchJson<{ organizations: OrganizationSummary[] }>(
      `${API_BASE}/api/v1/organizations/me`
    );
  },

  async listAgents(limit = 50): Promise<AgentDefinitionResponse[]> {
    return fetchJson<AgentDefinitionResponse[]>(`${API_BASE}/api/v1/agents?limit=${limit}`);
  },

  async createAgent(payload: AgentDefinitionCreate): Promise<AgentDefinitionResponse> {
    return fetchJson<AgentDefinitionResponse>(`${API_BASE}/api/v1/agents`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async startAgentRun(agentId: string, payload: AgentRunCreate): Promise<AgentRunResponse> {
    return fetchJson<AgentRunResponse>(
      `${API_BASE}/api/v1/agents/${encodeURIComponent(agentId)}/runs`,
      { method: 'POST', body: JSON.stringify(payload) }
    );
  },

  async getRunChildren(runId: string): Promise<AgentRunResponse[]> {
    return fetchJson<AgentRunResponse[]>(
      `${API_BASE}/api/v1/agents/runs/${encodeURIComponent(runId)}/children`
    );
  },

  async getRunDelegations(runId: string): Promise<DelegationResponse[]> {
    return fetchJson<DelegationResponse[]>(
      `${API_BASE}/api/v1/agents/runs/${encodeURIComponent(runId)}/delegations`
    );
  },

  async getRunSteps(runId: string): Promise<AgentStepResponse[]> {
    return fetchJson<AgentStepResponse[]>(
      `${API_BASE}/api/v1/agents/runs/${encodeURIComponent(runId)}/steps`
    );
  },

  async listFiles(limit = 100): Promise<StoredFileResponse[]> {
    return fetchJson<StoredFileResponse[]>(`${API_BASE}/api/v1/files?limit=${limit}`);
  },

  async uploadFile(file: File): Promise<StoredFileResponse> {
    const form = new FormData();
    form.append('file', file);
    return fetchJson<StoredFileResponse>(`${API_BASE}/api/v1/files`, {
      method: 'POST',
      body: form,
    });
  },

  async deleteFile(fileId: string): Promise<void> {
    return fetchJson<void>(`${API_BASE}/api/v1/files/${encodeURIComponent(fileId)}`, {
      method: 'DELETE',
    });
  },

  async indexFile(fileId: string): Promise<IndexFileResponse> {
    return fetchJson<IndexFileResponse>(
      `${API_BASE}/api/v1/rag/files/${encodeURIComponent(fileId)}/index`,
      { method: 'POST' }
    );
  },

  async ragStatus(): Promise<RagStatusResponse> {
    return fetchJson<RagStatusResponse>(`${API_BASE}/api/v1/rag/status`);
  },

  async ragRetrieve(payload: RetrieveRequest): Promise<RetrieveResponse> {
    return fetchJson<RetrieveResponse>(`${API_BASE}/api/v1/rag/retrieve`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async listMemory(limit = 100): Promise<MemoryListResponse> {
    return fetchJson<MemoryListResponse>(`${API_BASE}/api/v1/memory?limit=${limit}`);
  },

  async searchMemory(query: string, kind?: MemoryKind): Promise<MemorySearchResponse> {
    const params = new URLSearchParams({ q: query });
    if (kind) params.set('kind', kind);
    return fetchJson<MemorySearchResponse>(`${API_BASE}/api/v1/memory/search?${params.toString()}`);
  },

  async createMemory(payload: MemoryCreateRequest): Promise<MemoryResponse> {
    return fetchJson<MemoryResponse>(`${API_BASE}/api/v1/memory`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async deleteMemory(recordId: string): Promise<void> {
    return fetchJson<void>(`${API_BASE}/api/v1/memory/${encodeURIComponent(recordId)}`, {
      method: 'DELETE',
    });
  },

  async listConversations(limit = 50): Promise<ConversationListResponse> {
    return fetchJson<ConversationListResponse>(`${API_BASE}/api/v1/conversations?limit=${limit}`);
  },

  async createConversation(payload: ConversationCreate): Promise<ConversationResponse> {
    return fetchJson<ConversationResponse>(`${API_BASE}/api/v1/conversations`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async listMessages(conversationId: string, limit = 100): Promise<MessageListResponse> {
    const params = new URLSearchParams({
      conversation_id: conversationId,
      limit: String(limit),
    });
    return fetchJson<MessageListResponse>(`${API_BASE}/api/v1/messages?${params.toString()}`);
  },

  async createMessage(payload: MessageCreate): Promise<MessageResponse> {
    return fetchJson<MessageResponse>(`${API_BASE}/api/v1/messages`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  /**
   * POST /api/v1/conversations/chat/stream (SSE). The endpoint streams
   * `{event:'delta',content}` / `{event:'done'}` / `{event:'error'}`
   * frames and does NOT persist messages; callers save user/assistant
   * messages via createMessage. Resolves with the full assistant text.
   */
  async streamChat(payload: MessageCreate, onDelta: (delta: string) => void): Promise<string> {
    const token = getStoredAccessToken();
    const response = await fetch(`${API_BASE}/api/v1/conversations/chat/stream`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify(payload),
    });
    if (!response.ok) {
      if (response.status === 401) clearStoredTokens();
      throw await parseApiError(response);
    }
    if (!response.body) {
      throw new ApiError('Streaming response had no body', response.status);
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let full = '';
    const handleFrame = (frame: string) => {
      for (const line of frame.split('\n')) {
        if (!line.startsWith('data:')) continue;
        const data = line.slice('data:'.length).trim();
        if (!data) continue;
        const event = JSON.parse(data) as {
          event?: string;
          content?: string;
          error?: string;
        };
        if (event.event === 'error') {
          throw new ApiError(event.error ?? 'Chat stream failed', 502);
        }
        if (event.event === 'delta' && event.content) {
          full += event.content;
          onDelta(event.content);
        }
      }
    };
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let boundary = buffer.indexOf('\n\n');
      while (boundary >= 0) {
        handleFrame(buffer.slice(0, boundary));
        buffer = buffer.slice(boundary + 2);
        boundary = buffer.indexOf('\n\n');
      }
    }
    if (buffer.trim()) handleFrame(buffer);
    return full;
  },

  async listProviders(): Promise<ProviderResponse[]> {
    return fetchJson<ProviderResponse[]>(`${API_BASE}/api/v1/providers`);
  },

  async searchStatus(): Promise<SearchStatusResponse> {
    return fetchJson<SearchStatusResponse>(`${API_BASE}/api/v1/search/status`);
  },
};

export { ApiError };
