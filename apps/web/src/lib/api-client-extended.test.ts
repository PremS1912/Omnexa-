import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { AUTH_STORAGE_KEYS, ApiError, apiClient } from './api-client';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('apiClient extended endpoints', () => {
  const originalFetch = global.fetch;

  beforeEach(() => {
    sessionStorage.clear();
    sessionStorage.setItem(AUTH_STORAGE_KEYS.ACCESS_TOKEN, 'tok');
    global.fetch = vi.fn();
  });

  afterEach(() => {
    global.fetch = originalFetch;
    sessionStorage.clear();
  });

  it('lists agents and starts a run against the real routes', async () => {
    vi.mocked(global.fetch)
      .mockResolvedValueOnce(jsonResponse([]))
      .mockResolvedValueOnce(jsonResponse({ id: 'run-1', status: 'queued' }, 202));

    await apiClient.listAgents();
    expect(global.fetch).toHaveBeenNthCalledWith(1, '/api/v1/agents?limit=50', {
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', Authorization: 'Bearer tok' },
    });

    await apiClient.startAgentRun('agent-1', { goal: 'Grow signups' });
    expect(global.fetch).toHaveBeenNthCalledWith(2, '/api/v1/agents/agent-1/runs', {
      credentials: 'same-origin',
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: 'Bearer tok' },
      body: JSON.stringify({ goal: 'Grow signups' }),
    });
  });

  it('uploads a file as multipart without forcing a JSON content type', async () => {
    vi.mocked(global.fetch).mockResolvedValueOnce(
      jsonResponse({ id: 'file-1', filename: 'notes.txt' }, 201)
    );

    await apiClient.uploadFile(new File(['hello'], 'notes.txt', { type: 'text/plain' }));

    const call = vi.mocked(global.fetch).mock.calls[0];
    expect(call?.[0]).toBe('/api/v1/files');
    expect(call?.[1]?.method).toBe('POST');
    expect(call?.[1]?.body).toBeInstanceOf(FormData);
    const headers = (call?.[1]?.headers ?? {}) as Record<string, string>;
    expect(headers['Content-Type']).toBeUndefined();
    expect(headers.Authorization).toBe('Bearer tok');
  });

  it('queries RAG and searches memory with encoded params', async () => {
    vi.mocked(global.fetch)
      .mockResolvedValueOnce(jsonResponse({ query: 'pricing', results: [] }))
      .mockResolvedValueOnce(jsonResponse({ items: [], scores: [], total: 0, query: 'a b' }));

    await apiClient.ragRetrieve({ query: 'pricing', top_k: 5 });
    expect(global.fetch).toHaveBeenNthCalledWith(
      1,
      '/api/v1/rag/retrieve',
      expect.objectContaining({ method: 'POST' })
    );

    await apiClient.searchMemory('a b', 'fact');
    expect(global.fetch).toHaveBeenNthCalledWith(
      2,
      '/api/v1/memory/search?q=a+b&kind=fact',
      expect.anything()
    );
  });

  it('parses object-shaped error detail (gateway 503) into message and code', async () => {
    vi.mocked(global.fetch).mockResolvedValueOnce(
      jsonResponse(
        { detail: { code: 'gateway.provider_not_configured', message: 'No provider' } },
        503
      )
    );

    const err = await apiClient
      .streamChat({ conversation_id: 'c1', role: 'user', content: 'hi' }, () => undefined)
      .catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).status).toBe(503);
    expect((err as ApiError).code).toBe('gateway.provider_not_configured');
    expect((err as ApiError).message).toBe('No provider');
  });

  it('streams SSE deltas and resolves the full text', async () => {
    const body =
      'data: {"event":"delta","content":"Hel"}\n\n' +
      'data: {"event":"delta","content":"lo"}\n\n' +
      'data: {"event":"done","done":true}\n\n';
    vi.mocked(global.fetch).mockResolvedValueOnce(
      new Response(body, { status: 200, headers: { 'Content-Type': 'text/event-stream' } })
    );

    const deltas: string[] = [];
    const full = await apiClient.streamChat(
      { conversation_id: 'c1', role: 'user', content: 'hi' },
      (d) => deltas.push(d)
    );
    expect(deltas).toEqual(['Hel', 'lo']);
    expect(full).toBe('Hello');
    expect(global.fetch).toHaveBeenCalledWith(
      '/api/v1/conversations/chat/stream',
      expect.objectContaining({ method: 'POST' })
    );
  });

  it('rejects when the stream emits an error frame', async () => {
    vi.mocked(global.fetch).mockResolvedValueOnce(
      new Response('data: {"event":"error","error":"provider down"}\n\n', { status: 200 })
    );
    await expect(
      apiClient.streamChat({ conversation_id: 'c1', role: 'user', content: 'hi' }, () => undefined)
    ).rejects.toThrow('provider down');
  });
});
