import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { AUTH_STORAGE_KEYS, ApiError, apiClient } from './api-client';

describe('apiClient', () => {
  const originalFetch = global.fetch;

  beforeEach(() => {
    sessionStorage.clear();
    global.fetch = vi.fn();
  });

  afterEach(() => {
    global.fetch = originalFetch;
    sessionStorage.clear();
  });

  describe('Authentication flow', () => {
    it('stores token pair in sessionStorage upon successful login', async () => {
      const mockTokens = {
        access_token: 'test-access-token',
        refresh_token: 'test-refresh-token',
        token_type: 'Bearer',
        expires_in: 3600,
      };

      vi.mocked(global.fetch).mockResolvedValueOnce(
        new Response(JSON.stringify(mockTokens), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      );

      const result = await apiClient.login({
        email: 'user@example.com',
        password: 'password123',
      });

      expect(result).toEqual(mockTokens);
      expect(sessionStorage.getItem(AUTH_STORAGE_KEYS.ACCESS_TOKEN)).toBe('test-access-token');
      expect(sessionStorage.getItem(AUTH_STORAGE_KEYS.REFRESH_TOKEN)).toBe('test-refresh-token');
      expect(global.fetch).toHaveBeenCalledWith('/api/v1/auth/login', {
        credentials: 'same-origin',
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: 'user@example.com', password: 'password123' }),
      });
    });

    it('stores token pair in sessionStorage upon successful registration', async () => {
      const mockRegisterResponse = {
        user: {
          id: 'user-123',
          email: 'newuser@example.com',
          first_name: 'John',
          last_name: 'Doe',
        },
        organization: {
          id: 'org-123',
          name: "John's Org",
          slug: 'newuser',
        },
        tokens: {
          access_token: 'registered-access-token',
          refresh_token: 'registered-refresh-token',
          token_type: 'Bearer',
          expires_in: 3600,
        },
      };

      vi.mocked(global.fetch).mockResolvedValueOnce(
        new Response(JSON.stringify(mockRegisterResponse), {
          status: 201,
          headers: { 'Content-Type': 'application/json' },
        })
      );

      const result = await apiClient.register({
        email: 'newuser@example.com',
        password: 'password123',
        first_name: 'John',
        last_name: 'Doe',
      });

      expect(result).toEqual(mockRegisterResponse);
      expect(sessionStorage.getItem(AUTH_STORAGE_KEYS.ACCESS_TOKEN)).toBe(
        'registered-access-token'
      );
      expect(sessionStorage.getItem(AUTH_STORAGE_KEYS.REFRESH_TOKEN)).toBe(
        'registered-refresh-token'
      );
    });

    it('clears stored tokens on logout', async () => {
      sessionStorage.setItem(AUTH_STORAGE_KEYS.ACCESS_TOKEN, 'existing-token');
      sessionStorage.setItem(AUTH_STORAGE_KEYS.REFRESH_TOKEN, 'existing-refresh');

      vi.mocked(global.fetch).mockResolvedValueOnce(
        new Response(JSON.stringify({ message: 'Logged out' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      );

      await apiClient.logout();

      expect(sessionStorage.getItem(AUTH_STORAGE_KEYS.ACCESS_TOKEN)).toBeNull();
      expect(sessionStorage.getItem(AUTH_STORAGE_KEYS.REFRESH_TOKEN)).toBeNull();
      // Logout revokes the refresh token, not the access token.
      expect(global.fetch).toHaveBeenCalledWith('/api/v1/auth/logout', {
        credentials: 'same-origin',
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: 'Bearer existing-refresh',
        },
      });
    });

    it('clears stored tokens and resolves when logout request fails', async () => {
      sessionStorage.setItem(AUTH_STORAGE_KEYS.ACCESS_TOKEN, 'existing-token');
      sessionStorage.setItem(AUTH_STORAGE_KEYS.REFRESH_TOKEN, 'existing-refresh');
      vi.mocked(global.fetch).mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: 'nope' }), {
          status: 401,
          headers: { 'Content-Type': 'application/json' },
        })
      );
      await expect(apiClient.logout()).resolves.toBeUndefined();
      expect(sessionStorage.getItem(AUTH_STORAGE_KEYS.ACCESS_TOKEN)).toBeNull();
      expect(sessionStorage.getItem(AUTH_STORAGE_KEYS.REFRESH_TOKEN)).toBeNull();
    });

    it('attaches Authorization header when access token is present', async () => {
      sessionStorage.setItem(AUTH_STORAGE_KEYS.ACCESS_TOKEN, 'valid-bearer-token');

      vi.mocked(global.fetch).mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            id: 'user-id',
            email: 'user@example.com',
            organizations: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } }
        )
      );

      await apiClient.getMe();

      expect(global.fetch).toHaveBeenCalledWith('/api/v1/auth/me', {
        credentials: 'same-origin',
        headers: {
          'Content-Type': 'application/json',
          Authorization: 'Bearer valid-bearer-token',
        },
      });
    });

    it('does not attach Authorization header when token is absent', async () => {
      vi.mocked(global.fetch).mockResolvedValueOnce(
        new Response(JSON.stringify({ status: 'ok', timestamp: '2024-01-01T00:00:00Z' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      );

      await apiClient.getHealth();

      const callArgs = vi.mocked(global.fetch).mock.calls[0];
      expect(callArgs).toBeDefined();
      if (callArgs) {
        const headers = (callArgs[1]?.headers ?? {}) as Record<string, string>;
        expect(headers.Authorization).toBeUndefined();
      }
    });

    it('clears stored tokens and throws ApiError when receiving 401', async () => {
      sessionStorage.setItem(AUTH_STORAGE_KEYS.ACCESS_TOKEN, 'expired-token');

      vi.mocked(global.fetch).mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: 'Invalid token' }), {
          status: 401,
          headers: { 'Content-Type': 'application/json' },
        })
      );

      await expect(apiClient.getJobs()).rejects.toThrow(ApiError);
      expect(sessionStorage.getItem(AUTH_STORAGE_KEYS.ACCESS_TOKEN)).toBeNull();
    });
  });
});
