import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { AUTH_STORAGE_KEYS, ApiError, apiClient, clearLegacyTokenStorage } from './api-client';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function callHeaders(index = 0): Record<string, string> {
  const call = vi.mocked(global.fetch).mock.calls[index];
  return (call?.[1]?.headers ?? {}) as Record<string, string>;
}

describe('apiClient session handling (H8/H9)', () => {
  const originalFetch = global.fetch;

  beforeEach(() => {
    sessionStorage.clear();
    localStorage.clear();
    apiClient.clearSession();
    global.fetch = vi.fn();
  });

  afterEach(() => {
    global.fetch = originalFetch;
    apiClient.clearSession();
    sessionStorage.clear();
    localStorage.clear();
    vi.useRealTimers();
  });

  it('keeps the access token in memory only on login; refresh token never stored', async () => {
    vi.mocked(global.fetch).mockResolvedValueOnce(
      jsonResponse({
        access_token: 'access-1',
        refresh_token: 'refresh-1',
        token_type: 'Bearer',
        expires_in: 900,
      })
    );

    const result = await apiClient.login({ email: 'user@example.com', password: 'password123' });

    expect(result.access_token).toBe('access-1');
    expect(apiClient.getAccessToken()).toBe('access-1');
    expect(sessionStorage.getItem(AUTH_STORAGE_KEYS.ACCESS_TOKEN)).toBeNull();
    expect(sessionStorage.getItem(AUTH_STORAGE_KEYS.REFRESH_TOKEN)).toBeNull();
    expect(localStorage.getItem(AUTH_STORAGE_KEYS.REFRESH_TOKEN)).toBeNull();
    expect(global.fetch).toHaveBeenCalledWith(
      '/api/v1/auth/login',
      expect.objectContaining({ credentials: 'include', method: 'POST' })
    );
    expect(callHeaders().Authorization).toBeUndefined();
  });

  it('works when the backend stops returning a refresh token in the body', async () => {
    vi.mocked(global.fetch).mockResolvedValueOnce(
      jsonResponse({ access_token: 'access-2', token_type: 'Bearer', expires_in: 900 })
    );
    await apiClient.login({ email: 'user@example.com', password: 'password123' });
    expect(apiClient.getAccessToken()).toBe('access-2');
  });

  it('accepts refresh_token: null (cookie-only backend body) on login', async () => {
    // Regression 2026-12-21: backend returns refresh_token: null
    // (httpOnly cookie only); schema rejected it as unexpected shape.
    vi.mocked(global.fetch).mockResolvedValueOnce(
      jsonResponse({
        access_token: 'access-null',
        refresh_token: null,
        token_type: 'Bearer',
        expires_in: 900,
      })
    );
    const result = await apiClient.login({ email: 'user@example.com', password: 'password123' });
    expect(result.access_token).toBe('access-null');
    expect(apiClient.getAccessToken()).toBe('access-null');
  });

  it('accepts refresh_token: null on register and cookie refresh', async () => {
    vi.mocked(global.fetch).mockResolvedValueOnce(
      jsonResponse(
        {
          user: { id: 'u1', email: 'a@b.c', first_name: null, last_name: null },
          organization: { id: 'o1', name: 'Org', slug: 'org' },
          tokens: { access_token: 'reg-access', refresh_token: null, expires_in: 900 },
        },
        201
      )
    );
    await apiClient.register({ email: 'a@b.c', password: 'password123' });
    expect(apiClient.getAccessToken()).toBe('reg-access');

    vi.mocked(global.fetch)
      .mockResolvedValueOnce(jsonResponse({ detail: 'expired' }, 401))
      .mockResolvedValueOnce(
        jsonResponse({ access_token: 'refreshed', refresh_token: null, expires_in: 900 })
      )
      .mockResolvedValueOnce(jsonResponse({ id: 'u1', email: 'a@b.c', organizations: [] }));
    const me = await apiClient.getMe();
    expect(me.id).toBe('u1');
    expect(apiClient.getAccessToken()).toBe('refreshed');
  });

  it('accepts degraded/unknown self-healing status with null provider', async () => {
    vi.mocked(global.fetch).mockResolvedValueOnce(
      jsonResponse({
        status: 'unknown',
        provider: null,
        error_class: null,
        detail: 'Not checked yet; run diagnosis',
        owner_action: null,
        guidance_url: null,
        circuit_state: 'closed',
        last_checked_at: null,
        last_auto_fix: null,
        last_incident: null,
      })
    );
    const status = await apiClient.getSelfHealingStatus();
    expect(status.status).toBe('unknown');
    expect(status.provider).toBeNull();
  });

  it('clears legacy tokens from web storage (migration)', () => {
    sessionStorage.setItem(AUTH_STORAGE_KEYS.ACCESS_TOKEN, 'old-access');
    sessionStorage.setItem(AUTH_STORAGE_KEYS.REFRESH_TOKEN, 'old-refresh');
    localStorage.setItem(AUTH_STORAGE_KEYS.REFRESH_TOKEN, 'old-refresh');
    clearLegacyTokenStorage();
    expect(sessionStorage.getItem(AUTH_STORAGE_KEYS.ACCESS_TOKEN)).toBeNull();
    expect(sessionStorage.getItem(AUTH_STORAGE_KEYS.REFRESH_TOKEN)).toBeNull();
    expect(localStorage.getItem(AUTH_STORAGE_KEYS.REFRESH_TOKEN)).toBeNull();
  });

  it('failed login does not wipe an existing valid session', async () => {
    apiClient.setSessionTokens({ access_token: 'still-valid' });
    vi.mocked(global.fetch).mockResolvedValueOnce(
      jsonResponse({ detail: 'Invalid email or password' }, 401)
    );
    await expect(apiClient.login({ email: 'user@example.com', password: 'wrong' })).rejects.toThrow(
      ApiError
    );
    expect(apiClient.getAccessToken()).toBe('still-valid');
    // And no refresh was attempted for the login request itself.
    expect(global.fetch).toHaveBeenCalledTimes(1);
  });

  it('refreshes on 401 via the cookie and retries the request once', async () => {
    apiClient.setSessionTokens({ access_token: 'expired' });
    vi.mocked(global.fetch)
      .mockResolvedValueOnce(jsonResponse({ detail: 'expired' }, 401))
      .mockResolvedValueOnce(jsonResponse({ access_token: 'fresh', expires_in: 900 }))
      .mockResolvedValueOnce(jsonResponse({ id: 'u1', email: 'a@b.c', organizations: [] }));

    const me = await apiClient.getMe();

    expect(me.email).toBe('a@b.c');
    expect(apiClient.getAccessToken()).toBe('fresh');
    expect(global.fetch).toHaveBeenCalledTimes(3);
    expect(vi.mocked(global.fetch).mock.calls[1]?.[0]).toBe('/api/v1/auth/refresh');
    expect(callHeaders(1).Authorization).toBeUndefined();
    expect(callHeaders(2).Authorization).toBe('Bearer fresh');
    expect(vi.mocked(global.fetch).mock.calls[1]?.[1]?.credentials).toBe('include');
    expect(vi.mocked(global.fetch).mock.calls[1]?.[1]?.body).toBeUndefined();
  });

  it('restores a session after reload: no access token, cookie refresh, retry', async () => {
    vi.mocked(global.fetch)
      .mockResolvedValueOnce(jsonResponse({ detail: 'no token' }, 401))
      .mockResolvedValueOnce(jsonResponse({ access_token: 'restored' }))
      .mockResolvedValueOnce(jsonResponse({ id: 'u1', email: 'a@b.c' }));
    const me = await apiClient.getMe();
    expect(me.id).toBe('u1');
    expect(apiClient.getAccessToken()).toBe('restored');
  });

  it('clears the session and throws when refresh also fails', async () => {
    apiClient.setSessionTokens({ access_token: 'expired' });
    vi.mocked(global.fetch)
      .mockResolvedValueOnce(jsonResponse({ detail: 'expired' }, 401))
      .mockResolvedValueOnce(jsonResponse({ detail: 'no cookie' }, 401));
    await expect(apiClient.getJobs()).rejects.toThrow(ApiError);
    expect(apiClient.getAccessToken()).toBeNull();
    expect(global.fetch).toHaveBeenCalledTimes(2);
  });

  it('does not retry more than once after a successful refresh', async () => {
    apiClient.setSessionTokens({ access_token: 'expired' });
    vi.mocked(global.fetch)
      .mockResolvedValueOnce(jsonResponse({ detail: 'expired' }, 401))
      .mockResolvedValueOnce(jsonResponse({ access_token: 'fresh' }))
      .mockResolvedValueOnce(jsonResponse({ detail: 'still no' }, 401));
    await expect(apiClient.getMe()).rejects.toThrow(ApiError);
    expect(global.fetch).toHaveBeenCalledTimes(3);
    expect(apiClient.getAccessToken()).toBeNull();
  });

  it('shares one refresh across parallel 401s (single-flight)', async () => {
    apiClient.setSessionTokens({ access_token: 'expired' });
    let refreshCalls = 0;
    vi.mocked(global.fetch).mockImplementation((url: string | URL | Request) => {
      const path = typeof url === 'string' ? url : url instanceof URL ? url.href : url.url;
      if (path.endsWith('/auth/refresh')) {
        refreshCalls += 1;
        return Promise.resolve(jsonResponse({ access_token: 'fresh' }));
      }
      const headers = callHeaders(vi.mocked(global.fetch).mock.calls.length - 1);
      if (headers.Authorization === 'Bearer fresh') {
        return Promise.resolve(
          path.includes('/jobs')
            ? jsonResponse({ items: [], has_more: false })
            : jsonResponse({ id: 'u1', email: 'a@b.c' })
        );
      }
      return Promise.resolve(jsonResponse({ detail: 'expired' }, 401));
    });

    const [me, jobs] = await Promise.all([apiClient.getMe(), apiClient.getJobs()]);
    expect(me.id).toBe('u1');
    expect(jobs.items).toEqual([]);
    expect(refreshCalls).toBe(1);
  });

  it('logout sends no Authorization header (cookie revocation) and clears locally', async () => {
    apiClient.setSessionTokens({ access_token: 'tok' });
    vi.mocked(global.fetch).mockResolvedValueOnce(jsonResponse({ message: 'Logged out' }));
    await apiClient.logout();
    expect(apiClient.getAccessToken()).toBeNull();
    expect(callHeaders().Authorization).toBeUndefined();
    expect(vi.mocked(global.fetch).mock.calls[0]?.[1]?.credentials).toBe('include');
  });

  it('logout resolves and clears locally even when the request fails', async () => {
    apiClient.setSessionTokens({ access_token: 'tok' });
    vi.mocked(global.fetch).mockResolvedValueOnce(jsonResponse({ detail: 'nope' }, 401));
    await expect(apiClient.logout()).resolves.toBeUndefined();
    expect(apiClient.getAccessToken()).toBeNull();
  });

  it('sends no token to health endpoints', async () => {
    apiClient.setSessionTokens({ access_token: 'tok' });
    vi.mocked(global.fetch).mockResolvedValueOnce(
      jsonResponse({ status: 'healthy', timestamp: '2026-12-19T00:00:00Z' })
    );
    await apiClient.getHealth();
    expect(callHeaders().Authorization).toBeUndefined();
  });

  it('attaches the in-memory token to authenticated requests', async () => {
    apiClient.setSessionTokens({ access_token: 'tok' });
    vi.mocked(global.fetch).mockResolvedValueOnce(jsonResponse({ id: 'u1', email: 'a@b.c' }));
    await apiClient.getMe();
    expect(callHeaders().Authorization).toBe('Bearer tok');
  });

  it('rejects a response with an unexpected shape instead of blind-casting', async () => {
    vi.mocked(global.fetch).mockResolvedValueOnce(jsonResponse({ nope: true }));
    const err = await apiClient.getMe().catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).code).toBe('invalid_response');
  });

  it('times out a hung request', async () => {
    vi.useFakeTimers();
    vi.mocked(global.fetch).mockImplementation(
      (_url, init) =>
        new Promise((_resolve, reject) => {
          init?.signal?.addEventListener('abort', () => {
            const err = new Error('aborted');
            err.name = 'AbortError';
            reject(err);
          });
        })
    );
    const promise = apiClient.getHealth({ timeoutMs: 1000 });
    const assertion = expect(promise).rejects.toMatchObject({ code: 'timeout' });
    await vi.advanceTimersByTimeAsync(1001);
    await assertion;
  });

  it('propagates caller cancellation as AbortError', async () => {
    const controller = new AbortController();
    vi.mocked(global.fetch).mockImplementation(
      (_url, init) =>
        new Promise((_resolve, reject) => {
          init?.signal?.addEventListener('abort', () => {
            const err = new Error('aborted');
            err.name = 'AbortError';
            reject(err);
          });
        })
    );
    const promise = apiClient.getJobs({}, { signal: controller.signal });
    const assertion = expect(promise).rejects.toMatchObject({ name: 'AbortError' });
    controller.abort();
    await assertion;
  });

  it('dedupes identical concurrent GETs', async () => {
    apiClient.setSessionTokens({ access_token: 'tok' });
    vi.mocked(global.fetch).mockImplementation(() =>
      Promise.resolve(jsonResponse({ items: [], has_more: false }))
    );
    const [a, b] = await Promise.all([
      apiClient.getJobs({ limit: 20 }),
      apiClient.getJobs({ limit: 20 }),
    ]);
    expect(a).toEqual(b);
    expect(global.fetch).toHaveBeenCalledTimes(1);
    // After settling, a later call fetches again (no stale caching).
    await apiClient.getJobs({ limit: 20 });
    expect(global.fetch).toHaveBeenCalledTimes(2);
  });

  it('clamps pagination limits', async () => {
    apiClient.setSessionTokens({ access_token: 'tok' });
    vi.mocked(global.fetch).mockImplementation(() => Promise.resolve(jsonResponse([])));
    await apiClient.listFiles(10_000);
    expect(vi.mocked(global.fetch).mock.calls[0]?.[0]).toBe('/api/v1/files?limit=100');
  });

  it('wraps network failures in a friendly ApiError', async () => {
    vi.mocked(global.fetch).mockRejectedValueOnce(new TypeError('Failed to fetch'));
    const err = await apiClient.getHealth().catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).code).toBe('network');
  });
});
