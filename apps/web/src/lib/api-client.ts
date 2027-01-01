import type { z } from 'zod';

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

import {
  agentDefinitionListSchema,
  agentDefinitionSchema,
  agentRunListSchema,
  agentRunSchema,
  agentStepListSchema,
  conversationListSchema,
  conversationSchema,
  delegationListSchema,
  healthSchema,
  indexFileSchema,
  jobListSchema,
  memoryListSchema,
  memoryRecordResponseSchema,
  memorySearchSchema,
  messageResponseSchema,
  messageListSchema,
  messageSchema,
  organizationsSchema,
  providerListSchema,
  ragStatusSchema,
  readinessSchema,
  registerResponseSchema,
  retrieveSchema,
  searchStatusSchema,
  selfHealingStatusSchema,
  storedFileListSchema,
  storedFileSchema,
  streamEventSchema,
  tokenPairSchema,
  userSummarySchema,
} from './schemas';

// Browser calls are ALWAYS same-origin: the Next.js server rewrites
// /api/* (and /healthz, /readyz) to the API (next.config.js), using
// API_PROXY_URL / API_PROXY_HOSTPORT / NEXT_PUBLIC_API_URL server-side.
// Calling the API origin directly from the browser makes the refresh
// cookie cross-site (e.g. *.onrender.com is a public suffix, so web and
// API subdomains are different sites) and SameSite=Lax then withholds
// it on POST /auth/refresh — the session was lost on every reload.
// NEXT_PUBLIC_API_URL therefore only configures the server-side proxy
// target and the CSP connect-src, never the browser base URL.
const API_BASE = '';

/** Base URL for API calls; empty means same-origin (Next rewrite proxy). */
export const apiBaseUrl = API_BASE;

/**
 * Legacy storage keys. Tokens are NO LONGER stored in web storage
 * (H9): the access token lives in memory only and the refresh token
 * is carried exclusively by the httpOnly cookie the API sets. These
 * keys exist only so old values can be migrated/cleared.
 */
export const AUTH_STORAGE_KEYS = {
  ACCESS_TOKEN: 'omnexa_access_token',
  REFRESH_TOKEN: 'omnexa_refresh_token',
} as const;

export interface TokenPair {
  access_token: string;
  /** Cookie-only; backend returns null in the body (or omits it). */
  refresh_token?: string | null;
  token_type?: string;
  expires_in?: number;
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

export interface OrganizationSummary {
  id: string;
  name: string;
  slug: string;
  role?: string;
}

/** GET /api/v1/self-healing/status response. */
export interface SelfHealingStatus {
  status: 'healthy' | 'degraded' | 'down' | 'unknown';
  provider?: string | null;
  error_class?: string | null;
  detail?: string | null;
  owner_action?: string | null;
  guidance_url?: string | null;
  circuit_state?: string | null;
  last_checked_at?: string | null;
  last_auto_fix?: string | null;
  last_incident?: Record<string, unknown> | null;
}

/** POST /api/v1/self-healing/diagnose: status plus the incident found. */
export interface SelfHealingDiagnoseResponse extends SelfHealingStatus {
  incident?: Record<string, unknown> | null;
}

export interface AuditFinding {
  category: string;
  severity: string;
  title: string;
  evidence?: string;
  fix?: string;
}
export interface AuditReport {
  id: string;
  url: string;
  final_url?: string;
  status: string;
  overall_score: number;
  scores: Record<string, number>;
  findings: AuditFinding[];
  top_fixes: string[];
  pages_sampled: number;
  created_at: string;
}
export interface ClientBrainState {
  profile: Record<string, unknown> | null;
  completeness: number;
  gate: string;
  missing: string[];
}
export interface CreatorItem {
  id: string;
  kind: string;
  title: string;
  body?: unknown;
  status: string;
  scheduled_date?: string | null;
  created_at?: string;
}
export interface BillingState {
  plan: string;
  status: string;
  stripe_configured: boolean;
  missing_env: string[];
  plans: { id: string; name: string; price_label: string; features: string[] }[];
  usage: Record<string, number>;
}
export interface MailStatus {
  configured: boolean;
  provider: string | null;
  missing_env: string[];
}

export class ApiError extends Error {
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

export function isAbortError(err: unknown): boolean {
  return err instanceof Error && err.name === 'AbortError';
}

function abortError(): Error {
  if (typeof DOMException !== 'undefined') {
    return new DOMException('The operation was aborted', 'AbortError');
  }
  const err = new Error('The operation was aborted');
  err.name = 'AbortError';
  return err;
}

// ---------------------------------------------------------------------------
// Session state: access token in memory only (H9).
// ---------------------------------------------------------------------------

let accessToken: string | null = null;

/** In-flight GET dedup; cleared on any auth change. */
const inFlightGets = new Map<string, Promise<unknown>>();

export function clearLegacyTokenStorage(): void {
  if (typeof window === 'undefined') return;
  for (const storage of [window.sessionStorage, window.localStorage]) {
    try {
      storage.removeItem(AUTH_STORAGE_KEYS.ACCESS_TOKEN);
      storage.removeItem(AUTH_STORAGE_KEYS.REFRESH_TOKEN);
    } catch {
      // Restricted storage context; nothing else we can do.
    }
  }
}

// Migrate on load: any tokens an older build left in web storage are
// removed. The httpOnly refresh cookie (set alongside them) restores
// the session via refreshSession(), so this does not log anyone out.
clearLegacyTokenStorage();

function getAccessToken(): string | null {
  return accessToken;
}

function setSessionTokens(tokens: { access_token: string }): void {
  accessToken = tokens.access_token;
  inFlightGets.clear();
  clearLegacyTokenStorage();
}

function clearSession(): void {
  accessToken = null;
  inFlightGets.clear();
  clearLegacyTokenStorage();
}

// ---------------------------------------------------------------------------
// Request plumbing: timeout, cancellation, refresh-on-401, dedup (H8/H10).
// ---------------------------------------------------------------------------

export interface RequestOptions {
  signal?: AbortSignal;
  timeoutMs?: number;
}

interface InternalOptions extends RequestOptions {
  /** Attach the access token and allow refresh-on-401. Default true. */
  auth?: boolean;
  /** Parse+validate the body even for this error status (readyz 503). */
  allowErrorStatus?: number;
  schema?: z.ZodTypeAny;
}

const DEFAULT_TIMEOUT_MS = 30_000;
const UPLOAD_TIMEOUT_MS = 120_000;
const STREAM_CONNECT_TIMEOUT_MS = 60_000;
const STREAM_IDLE_TIMEOUT_MS = 60_000;

function clampLimit(limit: number, max: number): number {
  if (!Number.isFinite(limit)) return max;
  return Math.min(max, Math.max(1, Math.trunc(limit)));
}

/**
 * Backend error bodies are not uniform: `detail` may be a string, a
 * `{ code, message }` object (e.g. gateway 503s), or a 422 list.
 */
const INTERNAL_ERROR_RE =
  /https?:\/\/|onrender\.com|omniroute|gateway|api[_-]?key|traceback|sqlalchemy|psycopg/i;

/** Never show raw internal detail (hostnames, provider names, JSON). */
export function sanitizeErrorMessage(message: string, status: number): string {
  if (status >= 500 || INTERNAL_ERROR_RE.test(message) || message.trim().startsWith('{')) {
    return 'The service is temporarily unavailable. Please try again in a moment.';
  }
  return message;
}

function apiErrorFromBody(status: number, statusText: string, bodyText: string): ApiError {
  let message = `HTTP ${status}${statusText ? `: ${statusText}` : ''}`;
  let code: string | undefined;
  try {
    const data = JSON.parse(bodyText) as {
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
    // Keep the HTTP status message.
  }
  return new ApiError(sanitizeErrorMessage(message, status), status, code);
}

async function parseApiError(response: Response): Promise<ApiError> {
  let text = '';
  try {
    text = await response.text();
  } catch {
    // Keep the HTTP status message.
  }
  return apiErrorFromBody(response.status, response.statusText, text);
}

function validate<T>(schema: z.ZodTypeAny | undefined, data: unknown, status: number): T {
  if (!schema) return data as T;
  const result = schema.safeParse(data);
  if (!result.success) {
    throw new ApiError(
      'The API returned an unexpected response shape.',
      status,
      'invalid_response',
      result.error.issues
    );
  }
  return result.data as T;
}

/**
 * Rotate the refresh cookie for a fresh access token (H8).
 * Single-flight: parallel 401s share one refresh request, which also
 * avoids refresh-token rotation races. Never sends a stored refresh
 * token — the httpOnly cookie is the only credential.
 */
type RefreshOutcome = 'refreshed' | 'invalid' | 'transient';
let refreshInFlight: Promise<RefreshOutcome> | null = null;

function refreshSession(): Promise<RefreshOutcome> {
  if (refreshInFlight) return refreshInFlight;
  refreshInFlight = (async () => {
    try {
      const tokens = await doFetch<TokenPair>(
        `${API_BASE}/api/v1/auth/refresh`,
        { method: 'POST' },
        { auth: false, schema: tokenPairSchema },
        true
      );
      setSessionTokens(tokens);
      return 'refreshed';
    } catch (err) {
      // 401/403 = session definitively gone. Network/429/5xx = the
      // session may still be valid; callers must not treat it as
      // logout (cold start / outage).
      return err instanceof ApiError && (err.status === 401 || err.status === 403)
        ? 'invalid'
        : 'transient';
    } finally {
      refreshInFlight = null;
    }
  })();
  return refreshInFlight;
}

async function doFetch<T>(
  url: string,
  init: RequestInit,
  options: InternalOptions,
  isRetry: boolean
): Promise<T> {
  const auth = options.auth !== false;
  const isFormData = typeof FormData !== 'undefined' && init.body instanceof FormData;
  const headers: Record<string, string> = {
    // FormData must set its own multipart Content-Type (with boundary).
    ...(isFormData ? {} : { 'Content-Type': 'application/json' }),
    ...((init.headers as Record<string, string> | undefined) ?? {}),
  };
  // No token on login/register/health/refresh/logout (auth: false),
  // so a stale token never leaks to public endpoints and a failed
  // login cannot wipe a valid session.
  if (auth && accessToken && !headers.Authorization) {
    headers.Authorization = `Bearer ${accessToken}`;
  }

  const controller = new AbortController();
  let timedOut = false;
  const timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS;
  const timer =
    timeoutMs > 0
      ? setTimeout(() => {
          timedOut = true;
          controller.abort();
        }, timeoutMs)
      : undefined;
  const onExternalAbort = () => controller.abort();
  if (options.signal) {
    if (options.signal.aborted) controller.abort();
    else options.signal.addEventListener('abort', onExternalAbort, { once: true });
  }

  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      // Always send the httpOnly refresh cookie, including when the
      // API base is a different origin.
      credentials: 'include',
      headers,
      signal: controller.signal,
    });
  } catch (err) {
    if (options.signal?.aborted) throw abortError();
    if (timedOut) {
      throw new ApiError(
        'The request timed out. Check your connection and try again.',
        0,
        'timeout'
      );
    }
    if (isAbortError(err)) throw err;
    throw new ApiError(
      'Could not reach the API. Check your connection and try again.',
      0,
      'network'
    );
  } finally {
    if (timer) clearTimeout(timer);
    options.signal?.removeEventListener('abort', onExternalAbort);
  }

  if (!response.ok && response.status !== options.allowErrorStatus) {
    if (response.status === 401 && auth && !isRetry) {
      // Access token expired (or page reloaded with only the cookie):
      // refresh once and retry the original request exactly once.
      const outcome = await refreshSession();
      if (outcome === 'refreshed') {
        return doFetch<T>(url, init, options, true);
      }
      if (outcome === 'transient') {
        throw new ApiError(
          'Could not verify your session. Please try again in a moment.',
          0,
          'network'
        );
      }
      clearSession();
    } else if (response.status === 401 && auth && isRetry) {
      clearSession();
    }
    throw await parseApiError(response);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  const text = await response.text();
  if (!text) return undefined as T;
  let data: unknown;
  try {
    data = JSON.parse(text) as unknown;
  } catch {
    throw new ApiError(
      'The API returned a non-JSON response.',
      response.status,
      'invalid_response'
    );
  }
  return validate<T>(options.schema, data, response.status);
}

/** In-flight GET dedup: identical concurrent GETs share one request. */

async function fetchJson<T>(
  url: string,
  init: RequestInit = {},
  options: InternalOptions = {}
): Promise<T> {
  const method = (init.method ?? 'GET').toUpperCase();
  const dedupable = method === 'GET' && !options.signal;
  if (!dedupable) return doFetch<T>(url, init, options, false);
  const existing = inFlightGets.get(url);
  if (existing) return existing as Promise<T>;
  const promise = doFetch<T>(url, init, options, false).finally(() => {
    inFlightGets.delete(url);
  });
  inFlightGets.set(url, promise);
  return promise;
}

// ---------------------------------------------------------------------------
// Upload via XHR so progress is real (fetch has no upload progress).
// ---------------------------------------------------------------------------

function uploadOnce(
  file: File,
  options: RequestOptions & { onProgress?: (percent: number) => void },
  isRetry: boolean
): Promise<StoredFileResponse> {
  return new Promise<StoredFileResponse>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    const form = new FormData();
    form.append('file', file);
    xhr.open('POST', `${API_BASE}/api/v1/files`);
    xhr.withCredentials = true;
    xhr.timeout = options.timeoutMs ?? UPLOAD_TIMEOUT_MS;
    if (accessToken) xhr.setRequestHeader('Authorization', `Bearer ${accessToken}`);

    const onAbort = () => xhr.abort();
    if (options.signal) {
      if (options.signal.aborted) {
        reject(abortError());
        return;
      }
      options.signal.addEventListener('abort', onAbort, { once: true });
    }
    const cleanup = () => options.signal?.removeEventListener('abort', onAbort);

    if (options.onProgress && xhr.upload) {
      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable && event.total > 0) {
          options.onProgress?.(Math.min(100, Math.round((event.loaded / event.total) * 100)));
        }
      };
    }
    xhr.onload = () => {
      cleanup();
      if (xhr.status === 401 && !isRetry) {
        void refreshSession().then((outcome) => {
          if (outcome === 'refreshed') {
            uploadOnce(file, options, true).then(resolve, reject);
          } else {
            clearSession();
            reject(apiErrorFromBody(xhr.status, xhr.statusText, xhr.responseText));
          }
        });
        return;
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          const data = JSON.parse(xhr.responseText) as unknown;
          resolve(validate<StoredFileResponse>(storedFileSchema, data, xhr.status));
        } catch (err) {
          reject(
            err instanceof ApiError
              ? err
              : new ApiError(
                  'The API returned a non-JSON response.',
                  xhr.status,
                  'invalid_response'
                )
          );
        }
        return;
      }
      if (xhr.status === 401) clearSession();
      reject(apiErrorFromBody(xhr.status, xhr.statusText, xhr.responseText));
    };
    xhr.onerror = () => {
      cleanup();
      reject(
        new ApiError('Could not reach the API. Check your connection and try again.', 0, 'network')
      );
    };
    xhr.ontimeout = () => {
      cleanup();
      reject(
        new ApiError('The upload timed out. Check your connection and try again.', 0, 'timeout')
      );
    };
    xhr.onabort = () => {
      cleanup();
      reject(abortError());
    };
    xhr.send(form);
  });
}

// ---------------------------------------------------------------------------
// Public client
// ---------------------------------------------------------------------------

export const apiClient = {
  getAccessToken,
  setSessionTokens,
  clearSession,
  refreshSession,

  async login(payload: LoginRequest, options?: RequestOptions): Promise<TokenPair> {
    const tokens = await fetchJson<TokenPair>(
      `${API_BASE}/api/v1/auth/login`,
      { method: 'POST', body: JSON.stringify(payload) },
      { ...options, auth: false, schema: tokenPairSchema }
    );
    setSessionTokens(tokens);
    return tokens;
  },

  async register(
    payload: RegistrationRequest,
    options?: RequestOptions
  ): Promise<RegisterResponse> {
    const data = await fetchJson<RegisterResponse>(
      `${API_BASE}/api/v1/auth/register`,
      { method: 'POST', body: JSON.stringify(payload) },
      { ...options, auth: false, schema: registerResponseSchema }
    );
    if (data?.tokens) setSessionTokens(data.tokens);
    return data;
  },

  async forgotPassword(email: string, options?: RequestOptions): Promise<{ message: string }> {
    return fetchJson<{ message: string }>(
      `${API_BASE}/api/v1/auth/forgot-password`,
      { method: 'POST', body: JSON.stringify({ email }) },
      { ...options, auth: false, schema: messageResponseSchema }
    );
  },

  async resetPassword(
    token: string,
    newPassword: string,
    options?: RequestOptions
  ): Promise<{ message: string }> {
    const result = await fetchJson<{ message: string }>(
      `${API_BASE}/api/v1/auth/reset-password`,
      { method: 'POST', body: JSON.stringify({ token, new_password: newPassword }) },
      { ...options, auth: false, schema: messageResponseSchema }
    );
    clearSession();
    return result;
  },

  async logout(options?: RequestOptions): Promise<void> {
    // The API revokes the refresh token from the httpOnly cookie.
    // A server/network failure must not trap the user in a session:
    // always clear local state and resolve; the caller redirects.
    try {
      await fetchJson<{ message: string }>(
        `${API_BASE}/api/v1/auth/logout`,
        { method: 'POST' },
        { ...options, auth: false }
      );
    } catch {
      // Session is cleared locally below regardless of server outcome.
    } finally {
      clearSession();
    }
  },

  async getMe(options?: RequestOptions): Promise<UserSummary> {
    return fetchJson<UserSummary>(
      `${API_BASE}/api/v1/auth/me`,
      {},
      {
        ...options,
        schema: userSummarySchema,
      }
    );
  },

  async getHealth(options?: RequestOptions): Promise<HealthResponse> {
    return fetchJson<HealthResponse>(
      `${API_BASE}/healthz`,
      {},
      {
        ...options,
        auth: false,
        schema: healthSchema,
      }
    );
  },

  async getReadiness(options?: RequestOptions): Promise<ReadinessResponse> {
    return fetchJson<ReadinessResponse>(
      `${API_BASE}/readyz`,
      {},
      {
        ...options,
        auth: false,
        allowErrorStatus: 503,
        schema: readinessSchema,
      }
    );
  },

  async getJobs(params: JobListParams = {}, options?: RequestOptions): Promise<JobListResponse> {
    const searchParams = new URLSearchParams();
    if (params?.cursor) searchParams.set('cursor', params.cursor);
    if (params?.limit !== undefined && params.limit !== null)
      searchParams.set('limit', String(clampLimit(params.limit, 100)));
    if (params?.status) searchParams.set('status', params.status);
    if (params?.type) searchParams.set('type', params.type);

    const queryString = searchParams.toString();
    const url = `${API_BASE}/api/v1/jobs${queryString ? `?${queryString}` : ''}`;
    return fetchJson<JobListResponse>(url, {}, { ...options, schema: jobListSchema });
  },

  async getAgentRuns(limit = 50, options?: RequestOptions): Promise<AgentRunResponse[]> {
    return fetchJson<AgentRunResponse[]>(
      `${API_BASE}/api/v1/agents/runs?limit=${clampLimit(limit, 100)}`,
      {},
      { ...options, schema: agentRunListSchema }
    );
  },

  async getAgentRun(runId: string, options?: RequestOptions): Promise<AgentRunResponse> {
    return fetchJson<AgentRunResponse>(
      `${API_BASE}/api/v1/agents/runs/${encodeURIComponent(runId)}`,
      {},
      { ...options, schema: agentRunSchema }
    );
  },

  async getMyOrganizations(
    options?: RequestOptions
  ): Promise<{ organizations: OrganizationSummary[] }> {
    return fetchJson<{ organizations: OrganizationSummary[] }>(
      `${API_BASE}/api/v1/organizations/me`,
      {},
      { ...options, schema: organizationsSchema }
    );
  },

  async listAgents(limit = 50, options?: RequestOptions): Promise<AgentDefinitionResponse[]> {
    return fetchJson<AgentDefinitionResponse[]>(
      `${API_BASE}/api/v1/agents?limit=${clampLimit(limit, 100)}`,
      {},
      { ...options, schema: agentDefinitionListSchema }
    );
  },

  async createAgent(
    payload: AgentDefinitionCreate,
    options?: RequestOptions
  ): Promise<AgentDefinitionResponse> {
    return fetchJson<AgentDefinitionResponse>(
      `${API_BASE}/api/v1/agents`,
      { method: 'POST', body: JSON.stringify(payload) },
      { ...options, schema: agentDefinitionSchema }
    );
  },

  async startAgentRun(
    agentId: string,
    payload: AgentRunCreate,
    options?: RequestOptions
  ): Promise<AgentRunResponse> {
    return fetchJson<AgentRunResponse>(
      `${API_BASE}/api/v1/agents/${encodeURIComponent(agentId)}/runs`,
      { method: 'POST', body: JSON.stringify(payload) },
      { ...options, schema: agentRunSchema }
    );
  },

  async getRunChildren(runId: string, options?: RequestOptions): Promise<AgentRunResponse[]> {
    return fetchJson<AgentRunResponse[]>(
      `${API_BASE}/api/v1/agents/runs/${encodeURIComponent(runId)}/children`,
      {},
      { ...options, schema: agentRunListSchema }
    );
  },

  async getRunDelegations(runId: string, options?: RequestOptions): Promise<DelegationResponse[]> {
    return fetchJson<DelegationResponse[]>(
      `${API_BASE}/api/v1/agents/runs/${encodeURIComponent(runId)}/delegations`,
      {},
      { ...options, schema: delegationListSchema }
    );
  },

  async getRunSteps(runId: string, options?: RequestOptions): Promise<AgentStepResponse[]> {
    return fetchJson<AgentStepResponse[]>(
      `${API_BASE}/api/v1/agents/runs/${encodeURIComponent(runId)}/steps`,
      {},
      { ...options, schema: agentStepListSchema }
    );
  },

  async listFiles(limit = 100, options?: RequestOptions): Promise<StoredFileResponse[]> {
    return fetchJson<StoredFileResponse[]>(
      `${API_BASE}/api/v1/files?limit=${clampLimit(limit, 100)}`,
      {},
      { ...options, schema: storedFileListSchema }
    );
  },

  async uploadFile(
    file: File,
    options?: RequestOptions & { onProgress?: (percent: number) => void }
  ): Promise<StoredFileResponse> {
    return uploadOnce(file, options ?? {}, false);
  },

  async deleteFile(fileId: string, options?: RequestOptions): Promise<void> {
    return fetchJson<void>(
      `${API_BASE}/api/v1/files/${encodeURIComponent(fileId)}`,
      { method: 'DELETE' },
      options
    );
  },

  async indexFile(fileId: string, options?: RequestOptions): Promise<IndexFileResponse> {
    return fetchJson<IndexFileResponse>(
      `${API_BASE}/api/v1/rag/files/${encodeURIComponent(fileId)}/index`,
      { method: 'POST' },
      { ...options, schema: indexFileSchema }
    );
  },

  async ragStatus(options?: RequestOptions): Promise<RagStatusResponse> {
    return fetchJson<RagStatusResponse>(
      `${API_BASE}/api/v1/rag/status`,
      {},
      {
        ...options,
        schema: ragStatusSchema,
      }
    );
  },

  async ragRetrieve(payload: RetrieveRequest, options?: RequestOptions): Promise<RetrieveResponse> {
    return fetchJson<RetrieveResponse>(
      `${API_BASE}/api/v1/rag/retrieve`,
      { method: 'POST', body: JSON.stringify(payload) },
      { ...options, schema: retrieveSchema }
    );
  },

  async listMemory(limit = 100, options?: RequestOptions): Promise<MemoryListResponse> {
    return fetchJson<MemoryListResponse>(
      `${API_BASE}/api/v1/memory?limit=${clampLimit(limit, 100)}`,
      {},
      { ...options, schema: memoryListSchema }
    );
  },

  async searchMemory(
    query: string,
    kind?: MemoryKind,
    options?: RequestOptions
  ): Promise<MemorySearchResponse> {
    const params = new URLSearchParams({ q: query, limit: '100' });
    if (kind) params.set('kind', kind);
    return fetchJson<MemorySearchResponse>(
      `${API_BASE}/api/v1/memory/search?${params.toString()}`,
      {},
      {
        ...options,
        schema: memorySearchSchema,
      }
    );
  },

  async createMemory(
    payload: MemoryCreateRequest,
    options?: RequestOptions
  ): Promise<MemoryResponse> {
    return fetchJson<MemoryResponse>(
      `${API_BASE}/api/v1/memory`,
      { method: 'POST', body: JSON.stringify(payload) },
      { ...options, schema: memoryRecordResponseSchema }
    );
  },

  async deleteMemory(recordId: string, options?: RequestOptions): Promise<void> {
    return fetchJson<void>(
      `${API_BASE}/api/v1/memory/${encodeURIComponent(recordId)}`,
      { method: 'DELETE' },
      options
    );
  },

  async listConversations(limit = 50, options?: RequestOptions): Promise<ConversationListResponse> {
    return fetchJson<ConversationListResponse>(
      `${API_BASE}/api/v1/conversations?limit=${clampLimit(limit, 100)}`,
      {},
      { ...options, schema: conversationListSchema }
    );
  },

  async createConversation(
    payload: ConversationCreate,
    options?: RequestOptions
  ): Promise<ConversationResponse> {
    return fetchJson<ConversationResponse>(
      `${API_BASE}/api/v1/conversations`,
      { method: 'POST', body: JSON.stringify(payload) },
      { ...options, schema: conversationSchema }
    );
  },

  async listMessages(
    conversationId: string,
    limit = 100,
    options?: RequestOptions
  ): Promise<MessageListResponse> {
    const params = new URLSearchParams({
      conversation_id: conversationId,
      limit: String(clampLimit(limit, 200)),
    });
    return fetchJson<MessageListResponse>(
      `${API_BASE}/api/v1/messages?${params.toString()}`,
      {},
      {
        ...options,
        schema: messageListSchema,
      }
    );
  },

  async createMessage(payload: MessageCreate, options?: RequestOptions): Promise<MessageResponse> {
    return fetchJson<MessageResponse>(
      `${API_BASE}/api/v1/messages`,
      { method: 'POST', body: JSON.stringify(payload) },
      { ...options, schema: messageSchema }
    );
  },

  /**
   * POST /api/v1/conversations/chat/stream (SSE). The endpoint streams
   * `{event:'delta',content}` / `{event:'done'}` / `{event:'error'}`
   * frames and does NOT persist messages; callers save user/assistant
   * messages via createMessage. Resolves with the full assistant text.
   * Pass an AbortSignal to stop generation; partial text already
   * delivered via onDelta remains the caller's to preserve.
   */
  async streamChat(
    payload: MessageCreate,
    onDelta: (delta: string) => void,
    options?: RequestOptions & { onStart?: () => void }
  ): Promise<string> {
    const attempt = async (isRetry: boolean): Promise<string> => {
      const controller = new AbortController();
      let connectTimedOut = false;
      const connectTimer = setTimeout(() => {
        connectTimedOut = true;
        controller.abort();
      }, options?.timeoutMs ?? STREAM_CONNECT_TIMEOUT_MS);
      const onExternalAbort = () => controller.abort();
      if (options?.signal) {
        if (options.signal.aborted) controller.abort();
        else options.signal.addEventListener('abort', onExternalAbort, { once: true });
      }

      let response: Response;
      try {
        response = await fetch(`${API_BASE}/api/v1/conversations/chat/stream`, {
          method: 'POST',
          credentials: 'include',
          headers: {
            'Content-Type': 'application/json',
            ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
          },
          body: JSON.stringify(payload),
          signal: controller.signal,
        });
      } catch (err) {
        if (options?.signal?.aborted) throw abortError();
        if (connectTimedOut) {
          throw new ApiError(
            'The chat request timed out. Check your connection and try again.',
            0,
            'timeout'
          );
        }
        if (isAbortError(err)) throw err;
        throw new ApiError(
          'Could not reach the API. Check your connection and try again.',
          0,
          'network'
        );
      } finally {
        clearTimeout(connectTimer);
      }

      if (!response.ok) {
        options?.signal?.removeEventListener('abort', onExternalAbort);
        if (response.status === 401 && !isRetry) {
          const outcome = await refreshSession();
          if (outcome === 'refreshed') return attempt(true);
          if (outcome === 'transient') {
            throw new ApiError(
              'Could not verify your session. Please try again in a moment.',
              0,
              'network'
            );
          }
          clearSession();
        } else if (response.status === 401) {
          clearSession();
        }
        throw await parseApiError(response);
      }
      if (!response.body) {
        options?.signal?.removeEventListener('abort', onExternalAbort);
        throw new ApiError('Streaming response had no body', response.status, 'invalid_response');
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let full = '';
      let streamError: ApiError | null = null;

      const handleFrame = (frame: string) => {
        const dataLines: string[] = [];
        for (const line of frame.split(/\r\n|\n|\r/)) {
          if (line.startsWith('data:')) dataLines.push(line.slice('data:'.length).trim());
        }
        const data = dataLines.join('\n');
        if (!data || data === '[DONE]') return;
        let parsed: unknown;
        try {
          parsed = JSON.parse(data) as unknown;
        } catch {
          // Malformed frame: skip it rather than killing the stream.
          return;
        }
        const result = streamEventSchema.safeParse(parsed);
        if (!result.success) return;
        const event = result.data as { event?: string; content?: string; error?: string };
        if (event.event === 'start') {
          options?.onStart?.();
          return;
        }
        if (event.event === 'error') {
          streamError = new ApiError(
            'AI is unavailable right now. Please try again later.',
            502,
            'stream_error'
          );
          return;
        }
        if (event.event === 'delta' && event.content) {
          full += event.content;
          onDelta(event.content);
        }
      };

      const drainFrames = (flush: boolean) => {
        for (;;) {
          const match = /\r\n\r\n|\n\n|\r\r/.exec(buffer);
          if (!match) break;
          handleFrame(buffer.slice(0, match.index));
          buffer = buffer.slice(match.index + match[0].length);
          if (streamError) return;
        }
        if (flush && buffer.trim()) {
          handleFrame(buffer);
          buffer = '';
        }
      };

      let idleTimedOut = false;
      try {
        for (;;) {
          if (options?.signal?.aborted) throw abortError();
          let idleTimer: ReturnType<typeof setTimeout> | undefined;
          const read = reader.read();
          const idle = new Promise<never>((_resolve, reject) => {
            idleTimer = setTimeout(() => {
              idleTimedOut = true;
              void reader.cancel().catch(() => undefined);
              reject(
                new ApiError('The chat stream stalled and was stopped. Try again.', 0, 'timeout')
              );
            }, STREAM_IDLE_TIMEOUT_MS);
          });
          // External abort cancels the reader so read() settles.
          const cancelOnAbort = () => {
            void reader.cancel().catch(() => undefined);
          };
          options?.signal?.addEventListener('abort', cancelOnAbort, { once: true });
          let chunk: ReadableStreamReadResult<Uint8Array>;
          try {
            chunk = await Promise.race([read, idle]);
          } finally {
            if (idleTimer) clearTimeout(idleTimer);
            options?.signal?.removeEventListener('abort', cancelOnAbort);
          }
          if (options?.signal?.aborted) throw abortError();
          if (chunk.done) break;
          buffer += decoder.decode(chunk.value, { stream: true });
          drainFrames(false);
          if (streamError) {
            const err: ApiError = streamError;
            throw err;
          }
        }
        // Flush any bytes the decoder held back (split multi-byte
        // characters) and process a trailing frame without a blank line.
        buffer += decoder.decode();
        drainFrames(true);
        if (streamError) {
          const err: ApiError = streamError;
          throw err;
        }
        if (options?.signal?.aborted) throw abortError();
        return full;
      } catch (err) {
        if (idleTimedOut && !isAbortError(err)) throw err;
        if (options?.signal?.aborted) throw abortError();
        throw err;
      } finally {
        options?.signal?.removeEventListener('abort', onExternalAbort);
        // Always cancel/release: error, abort and timeout paths must
        // not leave the connection hanging.
        try {
          await reader.cancel();
        } catch {
          // Already closed.
        }
        try {
          reader.releaseLock();
        } catch {
          // Already released.
        }
      }
    };
    return attempt(false);
  },

  async listProviders(options?: RequestOptions): Promise<ProviderResponse[]> {
    return fetchJson<ProviderResponse[]>(
      `${API_BASE}/api/v1/providers`,
      {},
      {
        ...options,
        schema: providerListSchema,
      }
    );
  },

  async searchStatus(options?: RequestOptions): Promise<SearchStatusResponse> {
    return fetchJson<SearchStatusResponse>(
      `${API_BASE}/api/v1/search/status`,
      {},
      {
        ...options,
        schema: searchStatusSchema,
      }
    );
  },

  async getSelfHealingStatus(options?: RequestOptions): Promise<SelfHealingStatus> {
    return fetchJson<SelfHealingStatus>(
      `${API_BASE}/api/v1/self-healing/status`,
      {},
      { ...options, schema: selfHealingStatusSchema }
    );
  },

  async diagnoseSelfHealing(options?: RequestOptions): Promise<SelfHealingDiagnoseResponse> {
    return fetchJson<SelfHealingDiagnoseResponse>(
      `${API_BASE}/api/v1/self-healing/diagnose`,
      { method: 'POST' },
      { ...options, schema: selfHealingStatusSchema }
    );
  },
  async createAudit(url: string, options?: RequestOptions): Promise<AuditReport> {
    return fetchJson<AuditReport>(
      `${API_BASE}/api/v1/audits`,
      { method: 'POST', body: JSON.stringify({ url }) },
      options
    );
  },
  async listAudits(options?: RequestOptions): Promise<{ items: AuditReport[] }> {
    return fetchJson<{ items: AuditReport[] }>(`${API_BASE}/api/v1/audits`, {}, options);
  },
  async getClientBrain(options?: RequestOptions): Promise<ClientBrainState> {
    return fetchJson<ClientBrainState>(`${API_BASE}/api/v1/client-brain`, {}, options);
  },
  async saveClientBrain(
    payload: Record<string, unknown>,
    options?: RequestOptions
  ): Promise<ClientBrainState> {
    return fetchJson<ClientBrainState>(
      `${API_BASE}/api/v1/client-brain`,
      { method: 'PUT', body: JSON.stringify(payload) },
      options
    );
  },
  async creatorStrategy(options?: RequestOptions): Promise<{ items: CreatorItem[] }> {
    return fetchJson<{ items: CreatorItem[] }>(
      `${API_BASE}/api/v1/client-brain/creator/strategy`,
      { method: 'POST', body: JSON.stringify({}) },
      options
    );
  },
  async creatorCalendar(days: number, options?: RequestOptions): Promise<{ items: CreatorItem[] }> {
    return fetchJson<{ items: CreatorItem[] }>(
      `${API_BASE}/api/v1/client-brain/creator/calendar`,
      { method: 'POST', body: JSON.stringify({ days }) },
      options
    );
  },
  async listCreatorItems(options?: RequestOptions): Promise<{ items: CreatorItem[] }> {
    return fetchJson<{ items: CreatorItem[] }>(
      `${API_BASE}/api/v1/client-brain/creator/items`,
      {},
      options
    );
  },
  async updateCreatorItem(
    id: string,
    payload: Record<string, unknown>,
    options?: RequestOptions
  ): Promise<CreatorItem> {
    return fetchJson<CreatorItem>(
      `${API_BASE}/api/v1/client-brain/creator/items/${encodeURIComponent(id)}`,
      { method: 'PATCH', body: JSON.stringify(payload) },
      options
    );
  },
  async creatorExport(options?: RequestOptions): Promise<{ text: string }> {
    return fetchJson<{ text: string }>(
      `${API_BASE}/api/v1/client-brain/creator/export`,
      {},
      options
    );
  },
  async creatorMetrics(
    payload: Record<string, unknown>,
    options?: RequestOptions
  ): Promise<unknown> {
    return fetchJson<unknown>(
      `${API_BASE}/api/v1/client-brain/creator/metrics`,
      { method: 'POST', body: JSON.stringify(payload) },
      options
    );
  },
  async creatorPublish(itemId: string, options?: RequestOptions): Promise<unknown> {
    return fetchJson<unknown>(
      `${API_BASE}/api/v1/client-brain/creator/publish`,
      { method: 'POST', body: JSON.stringify({ item_id: itemId }) },
      options
    );
  },
  async getBilling(options?: RequestOptions): Promise<BillingState> {
    return fetchJson<BillingState>(`${API_BASE}/api/v1/billing`, {}, options);
  },
  async billingCheckout(options?: RequestOptions): Promise<{ checkout_url: string }> {
    return fetchJson<{ checkout_url: string }>(
      `${API_BASE}/api/v1/billing/checkout`,
      { method: 'POST', body: JSON.stringify({ plan: 'pro' }) },
      options
    );
  },
  async mailStatus(options?: RequestOptions): Promise<MailStatus> {
    return fetchJson<MailStatus>(`${API_BASE}/api/v1/mail/status`, {}, options);
  },
};
