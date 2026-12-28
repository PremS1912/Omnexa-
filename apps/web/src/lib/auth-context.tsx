'use client';

import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';

import { ApiError, apiClient } from '@/lib/api-client';
import type { UserSummary } from '@/lib/api-client';

export type AuthStatus = 'loading' | 'authed' | 'anon' | 'error';

interface AuthContextValue {
  status: AuthStatus;
  user: UserSummary | null;
  error: string | null;
  /** Re-check the session against GET /api/v1/auth/me. */
  refresh: () => Promise<UserSummary | null>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

/**
 * Session state. The access token lives in memory only (api-client);
 * the refresh token is an httpOnly cookie. On load there is no access
 * token, so getMe() 401s once, the client refreshes via the cookie,
 * and retries — restoring the session across reloads without any
 * JS-readable long-lived credential. Latest check wins: a slow stale
 * response never overwrites a newer one.
 */
export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>('loading');
  const [user, setUser] = useState<UserSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const sequence = useRef(0);

  const refresh = useCallback(async (): Promise<UserSummary | null> => {
    const mine = ++sequence.current;
    // Cold starts (free-tier hosting) can take a while: retry transient
    // failures with backoff instead of dead-ending on the first timeout.
    // The documented sleep chain is 30-60s per hop (web -> API), and a
    // redeploying API answers fast 5xx through the proxy, so the retry
    // window must span over a minute, not ~17s.
    const delaysMs = [0, 2_000, 5_000, 10_000, 20_000, 30_000];
    let lastError: unknown = null;
    for (const delay of delaysMs) {
      if (delay > 0) await new Promise((r) => setTimeout(r, delay));
      if (sequence.current !== mine) return null;
      try {
        const me = await apiClient.getMe();
        if (sequence.current !== mine) return me;
        setUser(me);
        setError(null);
        setStatus('authed');
        return me;
      } catch (err) {
        if (sequence.current !== mine) return null;
        if (err instanceof ApiError && err.status === 401) {
          setUser(null);
          setError(null);
          setStatus('anon');
          return null;
        }
        lastError = err;
        // Any 5xx may be the proxy/API mid-redeploy or waking up
        // (including a plain 500), not a definitive session answer.
        const transient = err instanceof ApiError && (err.status === 0 || err.status >= 500);
        if (!transient) break;
        // else: server may still be waking up; keep 'loading' and retry.
      }
    }
    if (sequence.current !== mine) return null;
    setUser(null);
    setError(lastError instanceof Error ? lastError.message : 'Could not verify your session');
    setStatus('error');
    return null;
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const logout = useCallback(async () => {
    sequence.current += 1;
    try {
      await apiClient.logout();
    } finally {
      setUser(null);
      setError(null);
      setStatus('anon');
    }
  }, []);

  return (
    <AuthContext.Provider value={{ status, user, error, refresh, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>');
  return ctx;
}
