import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { ConversationResponse, MessageResponse } from '@omnexa/contracts';

import { apiClient } from '@/lib/api-client';

import { ChatPanel } from './ChatPanel';

vi.mock('@/lib/api-client', () => ({
  apiClient: {
    listConversations: vi.fn(),
    createConversation: vi.fn(),
    listMessages: vi.fn(),
    createMessage: vi.fn(),
    streamChat: vi.fn(),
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

  it('saves user message, streams reply, saves assistant message', async () => {
    const stored: MessageResponse[] = [];
    mockApi.createMessage.mockImplementation((payload) => {
      const saved = message(`m${stored.length + 1}`, payload.role, payload.content ?? '');
      stored.push(saved);
      return Promise.resolve(saved);
    });
    mockApi.listMessages.mockImplementation(() =>
      Promise.resolve({ items: [...stored], has_more: false })
    );
    mockApi.streamChat.mockImplementation((_payload, onDelta) => {
      onDelta('Hel');
      onDelta('lo');
      return Promise.resolve('Hello');
    });

    render(<ChatPanel />);
    await waitFor(() => expect(screen.getByLabelText('Message')).toBeInTheDocument());
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'Hi there' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));

    await waitFor(() => expect(screen.getByText('Hello')).toBeInTheDocument());
    expect(mockApi.createMessage).toHaveBeenNthCalledWith(1, {
      conversation_id: 'conv-1',
      role: 'user',
      content: 'Hi there',
    });
    expect(mockApi.streamChat).toHaveBeenCalledWith(
      { conversation_id: 'conv-1', role: 'user', content: 'Hi there' },
      expect.any(Function)
    );
    expect(mockApi.createMessage).toHaveBeenNthCalledWith(2, {
      conversation_id: 'conv-1',
      role: 'assistant',
      content: 'Hello',
    });
  });

  it('reports provider-unavailable honestly and keeps the saved user message', async () => {
    const stored: MessageResponse[] = [];
    mockApi.createMessage.mockImplementation((payload) => {
      const saved = message('m1', payload.role, payload.content ?? '');
      stored.push(saved);
      return Promise.resolve(saved);
    });
    mockApi.listMessages.mockImplementation(() =>
      Promise.resolve({ items: [...stored], has_more: false })
    );
    mockApi.streamChat.mockRejectedValue(new Error('No AI provider is configured.'));

    render(<ChatPanel />);
    await waitFor(() => expect(screen.getByLabelText('Message')).toBeInTheDocument());
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'Hi' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));

    await waitFor(() =>
      expect(screen.getByText(/No AI provider is configured/)).toBeInTheDocument()
    );
    expect(screen.getByText(/no reply was generated/)).toBeInTheDocument();
    expect(screen.getByText('Hi')).toBeInTheDocument();
  });
});
