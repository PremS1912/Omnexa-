'use client';

import { useCallback, useEffect, useState } from 'react';

import type { ConversationResponse, MessageResponse } from '@omnexa/contracts';

import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  cardClass,
  errorMessage,
  formatDate,
  inputClass,
  labelClass,
  primaryButtonClass,
  secondaryButtonClass,
} from '@/components/ui';
import { apiClient } from '@/lib/api-client';

export function ChatPanel() {
  const [conversations, setConversations] = useState<ConversationResponse[] | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [messages, setMessages] = useState<MessageResponse[]>([]);
  const [messagesLoading, setMessagesLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [title, setTitle] = useState('');
  const [draft, setDraft] = useState('');
  const [streamingText, setStreamingText] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const loadConversations = useCallback(async (selectFirst = false) => {
    setError(null);
    try {
      const result = await apiClient.listConversations();
      setConversations(result.items);
      if (selectFirst && result.items.length > 0) {
        setSelectedId((prev) => prev ?? result.items[0]?.id ?? null);
      }
    } catch (err) {
      setError(errorMessage(err, 'Failed to load conversations'));
    }
  }, []);

  const loadMessages = useCallback(async (conversationId: string) => {
    setMessagesLoading(true);
    try {
      const result = await apiClient.listMessages(conversationId);
      setMessages(result.items);
    } catch (err) {
      setActionError(errorMessage(err, 'Failed to load messages'));
    } finally {
      setMessagesLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadConversations(true);
  }, [loadConversations]);

  useEffect(() => {
    if (selectedId) void loadMessages(selectedId);
  }, [selectedId, loadMessages]);

  const createConversation = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy('create');
    setActionError(null);
    try {
      const created = await apiClient.createConversation({ title: title.trim() || undefined });
      setTitle('');
      await loadConversations();
      setSelectedId(created.id);
      setMessages([]);
    } catch (err) {
      setActionError(errorMessage(err, 'Failed to create conversation'));
    } finally {
      setBusy(null);
    }
  };

  const send = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedId || !draft.trim()) return;
    const content = draft.trim();
    setDraft('');
    setBusy('send');
    setActionError(null);
    setStreamingText('');
    try {
      // The stream endpoint does not persist; save the user message first,
      // stream the reply, then save the completed assistant message.
      await apiClient.createMessage({
        conversation_id: selectedId,
        role: 'user',
        content,
      });
      await loadMessages(selectedId);
      const reply = await apiClient.streamChat(
        { conversation_id: selectedId, role: 'user', content },
        (delta) => setStreamingText((prev) => (prev ?? '') + delta)
      );
      if (reply) {
        await apiClient.createMessage({
          conversation_id: selectedId,
          role: 'assistant',
          content: reply,
        });
      }
      setStreamingText(null);
      await loadMessages(selectedId);
    } catch (err) {
      // e.g. 503 gateway.provider_not_configured: the user message is
      // already saved; say so instead of pretending a reply exists.
      setStreamingText(null);
      setActionError(
        `${errorMessage(err, 'Chat failed')} (Your message was saved; no reply was generated.)`
      );
      await loadMessages(selectedId);
    } finally {
      setBusy(null);
    }
  };

  return (
    <>
      <PageHeader
        title="Chat"
        description="Conversations with streaming replies. Replies need a configured AI provider."
      />
      {actionError && (
        <div className="mb-4">
          <ErrorState title="Chat action failed" message={actionError} />
        </div>
      )}

      <div className="grid md:grid-cols-[16rem_1fr] gap-6 items-start">
        <section aria-label="Conversations" className={cardClass}>
          <form onSubmit={(e) => void createConversation(e)} className="space-y-2 mb-4">
            <div>
              <label htmlFor="conversation-title" className={labelClass}>
                New conversation title (optional)
              </label>
              <input
                id="conversation-title"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                className={inputClass}
                placeholder="Launch planning"
              />
            </div>
            <button type="submit" disabled={busy === 'create'} className={primaryButtonClass}>
              {busy === 'create' ? 'Creating…' : 'New conversation'}
            </button>
          </form>
          {conversations === null && !error && <LoadingState label="Loading conversations…" />}
          {error && (
            <ErrorState
              title="Failed to load conversations"
              message={error}
              onRetry={() => void loadConversations(true)}
            />
          )}
          {conversations?.length === 0 && (
            <p className="text-sm text-slate-500 dark:text-slate-400">
              No conversations yet. Create one to start chatting.
            </p>
          )}
          {conversations !== null && conversations.length > 0 && (
            <ul className="space-y-1" aria-label="Conversation list">
              {conversations.map((conversation) => (
                <li key={conversation.id}>
                  <button
                    type="button"
                    onClick={() => setSelectedId(conversation.id)}
                    aria-current={conversation.id === selectedId ? 'true' : undefined}
                    className={`w-full text-left px-3 py-2 rounded-lg text-sm ${
                      conversation.id === selectedId
                        ? 'bg-primary-600 text-white'
                        : 'text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-700'
                    }`}
                  >
                    {conversation.title ?? 'Untitled conversation'}
                    <span className="block text-xs opacity-75">
                      {formatDate(conversation.updated_at)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section aria-label="Messages" className={cardClass}>
          {!selectedId && (
            <EmptyState
              title="No conversation selected"
              hint="Create or select a conversation to see its messages."
            />
          )}
          {selectedId && messagesLoading && messages.length === 0 && (
            <LoadingState label="Loading messages…" />
          )}
          {selectedId && !messagesLoading && messages.length === 0 && streamingText === null && (
            <p className="text-sm text-slate-500 dark:text-slate-400 mb-4">
              No messages yet. Send the first one below.
            </p>
          )}
          <ol className="space-y-4 mb-4" aria-label="Message list">
            {messages.map((message) => (
              <li key={message.id} className={message.role === 'user' ? 'text-right' : 'text-left'}>
                <div
                  className={`inline-block max-w-[85%] text-left rounded-lg px-4 py-2 text-sm whitespace-pre-wrap ${
                    message.role === 'user'
                      ? 'bg-primary-600 text-white'
                      : 'bg-slate-100 dark:bg-slate-700 text-slate-900 dark:text-slate-100'
                  }`}
                >
                  <span className="block text-xs font-semibold opacity-75 mb-1">
                    {message.role}
                  </span>
                  {message.content ?? ''}
                </div>
              </li>
            ))}
            {streamingText !== null && (
              <li className="text-left">
                <div className="inline-block max-w-[85%] rounded-lg px-4 py-2 text-sm whitespace-pre-wrap bg-slate-100 dark:bg-slate-700 text-slate-900 dark:text-slate-100">
                  <span className="block text-xs font-semibold opacity-75 mb-1">
                    assistant (streaming…)
                  </span>
                  {streamingText || '…'}
                </div>
              </li>
            )}
          </ol>
          {selectedId && (
            <form onSubmit={(e) => void send(e)} className="flex flex-col sm:flex-row gap-2">
              <div className="flex-1">
                <label htmlFor="chat-draft" className="sr-only">
                  Message
                </label>
                <input
                  id="chat-draft"
                  required
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  disabled={busy === 'send'}
                  className={inputClass}
                  placeholder="Type a message…"
                />
              </div>
              <button
                type="submit"
                disabled={busy === 'send'}
                className={`${primaryButtonClass} shrink-0`}
              >
                {busy === 'send' ? 'Sending…' : 'Send'}
              </button>
              <button
                type="button"
                onClick={() => void loadMessages(selectedId)}
                className={`${secondaryButtonClass} shrink-0`}
              >
                Refresh
              </button>
            </form>
          )}
        </section>
      </div>
    </>
  );
}
