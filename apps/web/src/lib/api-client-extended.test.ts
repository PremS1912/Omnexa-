import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiError, apiClient } from './api-client';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('apiClient extended endpoints', () => {
  const originalFetch = global.fetch;

  beforeEach(() => {
    apiClient.clearSession();
    apiClient.setSessionTokens({ access_token: 'tok' });
    global.fetch = vi.fn();
  });

  afterEach(() => {
    global.fetch = originalFetch;
    apiClient.clearSession();
    vi.unstubAllGlobals();
  });

  it('always calls the API same-origin so the refresh cookie is first-party', async () => {
    vi.mocked(global.fetch).mockResolvedValueOnce(
      jsonResponse({ id: 'u1', email: 'a@example.com' })
    );
    await apiClient.getMe();
    const url = vi.mocked(global.fetch).mock.calls[0]?.[0] as string;
    expect(url.startsWith('/api/v1/auth/me')).toBe(true);
    expect(url).not.toMatch(/^https?:/);
  });

  it('parses a 503 readiness body instead of discarding it', async () => {
    vi.mocked(global.fetch).mockResolvedValueOnce(
      jsonResponse(
        {
          status: 'not_ready',
          timestamp: '2026-12-26T00:00:00Z',
          checks: [{ name: 'database', status: 'fail', detail: 'down' }],
        },
        503
      )
    );
    const readiness = await apiClient.getReadiness();
    expect(readiness.status).toBe('not_ready');
    expect(readiness.checks?.[0]?.name).toBe('database');
  });

  it('lists agents and starts a run against the real routes', async () => {
    vi.mocked(global.fetch)
      .mockResolvedValueOnce(jsonResponse([]))
      .mockResolvedValueOnce(jsonResponse({ id: 'run-1', status: 'queued' }, 202));

    await apiClient.listAgents();
    expect(global.fetch).toHaveBeenNthCalledWith(
      1,
      '/api/v1/agents?limit=50',
      expect.objectContaining({
        credentials: 'include',
        headers: { 'Content-Type': 'application/json', Authorization: 'Bearer tok' },
      })
    );

    await apiClient.startAgentRun('agent-1', { goal: 'Grow signups' });
    expect(global.fetch).toHaveBeenNthCalledWith(
      2,
      '/api/v1/agents/agent-1/runs',
      expect.objectContaining({ method: 'POST', body: JSON.stringify({ goal: 'Grow signups' }) })
    );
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
      '/api/v1/memory/search?q=a+b&limit=100&kind=fact',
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
    expect((err as ApiError).message).toMatch(/temporarily unavailable/);
  });

  it('streams SSE deltas with credentials and resolves the full text', async () => {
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
      expect.objectContaining({
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json', Authorization: 'Bearer tok' },
      })
    );
  });

  it('handles CRLF frames, malformed JSON, [DONE] and a trailing frame without blank line', async () => {
    const body =
      'data: {"event":"delta","content":"A"}\r\n\r\n' +
      'data: {not json}\r\n\r\n' +
      'data: [DONE]\r\n\r\n' +
      'data: {"event":"delta","content":"B"}';
    vi.mocked(global.fetch).mockResolvedValueOnce(new Response(body, { status: 200 }));

    const deltas: string[] = [];
    const full = await apiClient.streamChat(
      { conversation_id: 'c1', role: 'user', content: 'hi' },
      (d) => deltas.push(d)
    );
    expect(deltas).toEqual(['A', 'B']);
    expect(full).toBe('AB');
  });

  it('flushes the decoder so split multi-byte characters survive', async () => {
    const encoder = new TextEncoder();
    const frame = encoder.encode('data: {"event":"delta","content":"é"}\n\n');
    // Split inside the two-byte é sequence.
    const splitAt = frame.length - 5;
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(frame.slice(0, splitAt));
        controller.enqueue(frame.slice(splitAt));
        controller.close();
      },
    });
    vi.mocked(global.fetch).mockResolvedValueOnce(new Response(stream, { status: 200 }));

    const full = await apiClient.streamChat(
      { conversation_id: 'c1', role: 'user', content: 'hi' },
      () => undefined
    );
    expect(full).toBe('é');
  });

  it('rejects when the stream emits an error frame, keeping prior deltas delivered', async () => {
    vi.mocked(global.fetch).mockResolvedValueOnce(
      new Response(
        'data: {"event":"delta","content":"part"}\n\n' +
          'data: {"event":"error","error":"provider down"}\n\n',
        { status: 200 }
      )
    );
    const deltas: string[] = [];
    await expect(
      apiClient.streamChat({ conversation_id: 'c1', role: 'user', content: 'hi' }, (d) =>
        deltas.push(d)
      )
    ).rejects.toThrow(/AI is unavailable/);
    expect(deltas).toEqual(['part']);
  });

  it('refreshes and retries once when the stream request 401s', async () => {
    vi.mocked(global.fetch)
      .mockResolvedValueOnce(jsonResponse({ detail: 'expired' }, 401))
      .mockResolvedValueOnce(jsonResponse({ access_token: 'fresh' }))
      .mockResolvedValueOnce(
        new Response('data: {"event":"delta","content":"ok"}\n\n', { status: 200 })
      );
    const full = await apiClient.streamChat(
      { conversation_id: 'c1', role: 'user', content: 'hi' },
      () => undefined
    );
    expect(full).toBe('ok');
    expect(apiClient.getAccessToken()).toBe('fresh');
    expect(global.fetch).toHaveBeenCalledTimes(3);
  });

  it('cancels the reader and rejects with AbortError when the caller aborts', async () => {
    let cancelled = false;
    const encoder = new TextEncoder();
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(encoder.encode('data: {"event":"delta","content":"x"}\n\n'));
        // Never closes: simulates a long generation.
      },
      cancel() {
        cancelled = true;
      },
    });
    vi.mocked(global.fetch).mockResolvedValueOnce(new Response(stream, { status: 200 }));

    const controller = new AbortController();
    const deltas: string[] = [];
    const promise = apiClient.streamChat(
      { conversation_id: 'c1', role: 'user', content: 'hi' },
      (d) => {
        deltas.push(d);
        controller.abort();
      },
      { signal: controller.signal }
    );
    await expect(promise).rejects.toMatchObject({ name: 'AbortError' });
    expect(deltas).toEqual(['x']);
    expect(cancelled).toBe(true);
  });

  it('uploads via XHR with credentials, auth header and progress', async () => {
    const instances: MockXHR[] = [];
    class MockXHR {
      static DONE = 4;
      status = 201;
      statusText = 'Created';
      responseText = JSON.stringify({ id: 'file-1', filename: 'notes.txt' });
      withCredentials = false;
      timeout = 0;
      upload: { onprogress: ((e: ProgressEvent) => void) | null } = { onprogress: null };
      headers: Record<string, string> = {};
      method = '';
      url = '';
      body: unknown = null;
      onload: (() => void) | null = null;
      onerror: (() => void) | null = null;
      ontimeout: (() => void) | null = null;
      onabort: (() => void) | null = null;
      constructor() {
        instances.push(this);
      }
      open(method: string, url: string) {
        this.method = method;
        this.url = url;
      }
      setRequestHeader(name: string, value: string) {
        this.headers[name] = value;
      }
      send(body: unknown) {
        this.body = body;
        this.upload.onprogress?.({
          lengthComputable: true,
          loaded: 50,
          total: 100,
        } as ProgressEvent);
        this.onload?.();
      }
      abort() {
        this.onabort?.();
      }
    }
    vi.stubGlobal('XMLHttpRequest', MockXHR);

    const progress: number[] = [];
    const stored = await apiClient.uploadFile(
      new File(['hello'], 'notes.txt', { type: 'text/plain' }),
      { onProgress: (p) => progress.push(p) }
    );

    expect(stored.id).toBe('file-1');
    expect(progress).toEqual([50]);
    const xhr = instances[0];
    expect(xhr?.method).toBe('POST');
    expect(xhr?.url).toBe('/api/v1/files');
    expect(xhr?.withCredentials).toBe(true);
    expect(xhr?.headers.Authorization).toBe('Bearer tok');
    expect(xhr?.body).toBeInstanceOf(FormData);
  });
});
