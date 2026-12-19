'use client';

import { createContext, useCallback, useContext, useEffect, useState } from 'react';

import { ApiError, apiClient } from '@/lib/api-client';
import type { UserSummary } from '@/lib/api-client';

export type AuthStatus = 'loading' | 'authed' | 'anon' | 'error';

interface AuthContextValue {
  status: AuthStatus;
  user: UserSummary | null;
  error: string | null;
  /** Re-check the stored token against GET /api/v1/auth/me. */
  refresh: () => Promise<UserSummary | null>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

/**
 * Session state. Tokens stay where they already were: sessionStorage
 * (see api-client AUTH_STORAGE_KEYS) — cleared when the tab closes,
 * never persisted to localStorage or cookies by this app.
 */
export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>('loading');
  const [user, setUser] = useState<UserSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async (): Promise<UserSummary | null> => {
    if (!apiClient.getStoredAccessToken()) {
      setUser(null);
      setError(null);
      setStatus('anon');
      return null;
    }
    try {
      const me = await apiClient.getMe();
      setUser(me);
      setError(null);
      setStatus('authed');
      return me;
    } catch (err) {
      setUser(null);
      if (err instanceof ApiError && err.status === 401) {
        setError(null);
        setStatus('anon');
      } else {
        // Token exists but the API could not confirm it (e.g. offline).
        setError(err instanceof Error ? err.message : 'Could not verify your session');
        setStatus('error');
      }
      return null;
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const logout = useCallback(async () => {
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
