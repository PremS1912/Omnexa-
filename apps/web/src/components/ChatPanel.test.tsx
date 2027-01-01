import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { ConversationResponse, MessageResponse } from '@omnexa/contracts';

import { apiClient } from '@/lib/api-client';

import { ChatPanel } from './ChatPanel';

vi.mock('@/lib/api-client', () => ({
  isAbortError: (err: unknown) => err instanceof Error && err.name === 'AbortError',
  apiClient: {
    listConversations: vi.fn(),
    createConversation: vi.fn(),
    listMessages: vi.fn(),
    createMessage: vi.fn(),
    streamChat: vi.fn(),
    getClientBrain: vi
      .fn()
      .mockResolvedValue({ profile: null, completeness: 0, gate: 'discovery', missing: [] }),
  },
}));

const mockApi = vi.mocked(apiClient);
const now = '2026-12-19T00:00:00Z';

const conversation: ConversationResponse = {
  id: 'conv-1',
  organization_id: 'org-1',
  title: 'Launch planning',
  created_at: now,
  updated_at: now,
};

function message(id: string, role: string, content: string): MessageResponse {
  return {
    id,
    conversation_id: 'conv-1',
    organization_id: 'org-1',
    role,
    content,
    created_at: now,
    updated_at: now,
  };
}

// The streaming endpoint persists user+assistant server-side; mocks
// below simulate that (ChatPanel must NOT createMessage separately).
function streamPersists(
  stored: MessageResponse[],
  reply: string,
  opts: { failAfterStart?: boolean } = {}
) {
  return (
    payload: { content?: string },
    onDelta: (d: string) => void,
    options?: { onStart?: () => void }
  ) => {
    options?.onStart?.();
    stored.push(message(`u${stored.length}`, 'user', payload.content ?? ''));
    if (reply) {
      onDelta(reply);
      stored.push(message(`a${stored.length}`, 'assistant', reply));
    }
    return opts.failAfterStart
      ? Promise.reject(new Error('provider died'))
      : Promise.resolve(reply);
  };
}

describe('ChatPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockApi.listConversations.mockResolvedValue({ items: [conversation], has_more: false });
    mockApi.listMessages.mockResolvedValue({ items: [], has_more: false });
  });

  it('lists conversations and shows the empty message state', async () => {
    render(<ChatPanel />);
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /Launch planning/ })).toBeInTheDocument()
    );
    await waitFor(() => expect(screen.getByText(/No messages yet/)).toBeInTheDocument());
  });

  it('shows empty state when there are no conversations', async () => {
    mockApi.listConversations.mockResolvedValue({ items: [], has_more: false });
    render(<ChatPanel />);
    await waitFor(() => expect(screen.getByText(/No conversations yet/)).toBeInTheDocument());
    expect(screen.getByText('No conversation selected')).toBeInTheDocument();
  });

  it('streams once; server persists user+assistant (no duplicate createMessage)', async () => {
    const stored: MessageResponse[] = [];
    mockApi.listMessages.mockImplementation(() =>
      Promise.resolve({ items: [...stored], has_more: false })
    );
    mockApi.streamChat.mockImplementation(streamPersists(stored, 'Hello') as never);
    render(<ChatPanel />);
    await waitFor(() => expect(screen.getByLabelText('Message')).toBeInTheDocument());
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'Hi there' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));
    await waitFor(() => expect(screen.getByText('Hello')).toBeInTheDocument());
    expect(screen.getAllByText('Hi there')).toHaveLength(1);
    expect(mockApi.createMessage).not.toHaveBeenCalled();
    expect(mockApi.streamChat).toHaveBeenCalledTimes(1);
  });

  it('AI unavailable before start: friendly copy, draft kept, nothing saved', async () => {
    mockApi.streamChat.mockRejectedValue(new Error('raw internal detail'));
    render(<ChatPanel />);
    await waitFor(() => expect(screen.getByLabelText('Message')).toBeInTheDocument());
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'Hi' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));
    await waitFor(() =>
      expect(screen.getByText(/AI is unavailable right now/)).toBeInTheDocument()
    );
    expect(screen.queryByText(/raw internal detail/)).not.toBeInTheDocument();
    expect(screen.getByLabelText('Message')).toHaveValue('Hi');
    expect(mockApi.createMessage).not.toHaveBeenCalled();
  });

  it('keeps the draft when the stream never starts', async () => {
    mockApi.streamChat.mockRejectedValue(new Error('API down'));
    render(<ChatPanel />);
    await waitFor(() => expect(screen.getByLabelText('Message')).toBeInTheDocument());
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'Keep me' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));
    await waitFor(() => expect(screen.getByText(/was not sent/)).toBeInTheDocument());
    expect(screen.getByLabelText('Message')).toHaveValue('Keep me');
  });

  it('partial reply saved by server is shown once on stream failure', async () => {
    const stored: MessageResponse[] = [];
    mockApi.listMessages.mockImplementation(() =>
      Promise.resolve({ items: [...stored], has_more: false })
    );
    mockApi.streamChat.mockImplementation(
      streamPersists(stored, 'Partial ans', { failAfterStart: true }) as never
    );
    render(<ChatPanel />);
    await waitFor(() => expect(screen.getByLabelText('Message')).toBeInTheDocument());
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'Hi' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));
    await waitFor(() =>
      expect(screen.getByText(/AI is unavailable right now/)).toBeInTheDocument()
    );
    expect(screen.getAllByText('Partial ans')).toHaveLength(1);
    expect(mockApi.createMessage).not.toHaveBeenCalled();
  });

  it('stop button aborts generation and keeps the partial reply', async () => {
    const stored: MessageResponse[] = [];
    mockApi.createMessage.mockImplementation((payload) => {
      const saved = message(`m${stored.length + 1}`, payload.role ?? 'user', payload.content ?? '');
      stored.push(saved);
      return Promise.resolve(saved);
    });
    mockApi.listMessages.mockImplementation(() =>
      Promise.resolve({ items: [...stored], has_more: false })
    );
    mockApi.streamChat.mockImplementation(
      (_payload, onDelta, options) =>
        new Promise<string>((_resolve, reject) => {
          options?.onStart?.();
          stored.push(message('u1', 'user', 'Hi'));
          onDelta('Thinking');
          stored.push(message('a1', 'assistant', 'Thinking'));
          options?.signal?.addEventListener('abort', () => {
            const err = new Error('aborted');
            err.name = 'AbortError';
            reject(err);
          });
        })
    );

    render(<ChatPanel />);
    await waitFor(() => expect(screen.getByLabelText('Message')).toBeInTheDocument());
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'Hi' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));

    const stopButton = await screen.findByRole('button', { name: 'Stop generating' });
    fireEvent.click(stopButton);

    await waitFor(() =>
      expect(screen.getByText(/Stopped\. The partial reply was saved\./)).toBeInTheDocument()
    );
    expect(screen.getByText('Thinking')).toBeInTheDocument();
  });
});
