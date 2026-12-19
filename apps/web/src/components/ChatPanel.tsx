'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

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
import { apiClient, isAbortError } from '@/lib/api-client';

const CONVERSATION_LIMIT = 50;
const MESSAGE_LIMIT = 100;

export function ChatPanel() {
  const [conversations, setConversations] = useState<ConversationResponse[] | null>(null);
  const [conversationsHasMore, setConversationsHasMore] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [messages, setMessages] = useState<MessageResponse[]>([]);
  const [messagesLoading, setMessagesLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [title, setTitle] = useState('');
  const [draft, setDraft] = useState('');
  const [streamingText, setStreamingText] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  // Latest-wins guards: a slow response for a previously selected
  // conversation must never overwrite the current one.
  const conversationsSeq = useRef(0);
  const messagesSeq = useRef(0);
  const streamAbort = useRef<AbortController | null>(null);

  const clearBusy = useCallback((key: string) => {
    setBusy((prev) => (prev === key ? null : prev));
  }, []);

  const loadConversations = useCallback(async (selectFirst = false) => {
    const mine = ++conversationsSeq.current;
    try {
      const result = await apiClient.listConversations(CONVERSATION_LIMIT);
      if (conversationsSeq.current !== mine) return;
      setConversations(result.items);
      setConversationsHasMore(result.has_more ?? false);
      setError(null);
      if (selectFirst && result.items.length > 0) {
        setSelectedId((prev) => prev ?? result.items[0]?.id ?? null);
      }
    } catch (err) {
      if (conversationsSeq.current !== mine) return;
      setError(errorMessage(err, 'Failed to load conversations'));
    }
  }, []);

  const loadMessages = useCallback(async (conversationId: string) => {
    const mine = ++messagesSeq.current;
    setMessagesLoading(true);
    try {
      const result = await apiClient.listMessages(conversationId, MESSAGE_LIMIT);
      if (messagesSeq.current !== mine) return;
      setMessages(result.items);
    } catch (err) {
      if (messagesSeq.current !== mine) return;
      setActionError(errorMessage(err, 'Failed to load messages'));
    } finally {
      if (messagesSeq.current === mine) setMessagesLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadConversations(true);
  }, [loadConversations]);

  useEffect(() => {
    if (selectedId) void loadMessages(selectedId);
  }, [selectedId, loadMessages]);

  // Stop any in-flight stream when leaving the page.
  useEffect(() => () => streamAbort.current?.abort(), []);

  const createConversation = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy) return;
    setBusy('create');
    setActionError(null);
    setNotice(null);
    try {
      const created = await apiClient.createConversation({ title: title.trim() || undefined });
      setTitle('');
      await loadConversations();
      setMessages([]);
      setSelectedId(created.id);
    } catch (err) {
      setActionError(errorMessage(err, 'Failed to create conversation'));
    } finally {
      clearBusy('create');
    }
  };

  const send = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedId || !draft.trim() || busy === 'send') return;
    const conversationId = selectedId;
    const content = draft.trim();
    // The draft is NOT cleared until the user message is saved; on
    // failure it stays in the box so nothing the user typed is lost.
    setBusy('send');
    setActionError(null);
    setNotice(null);

    try {
      await apiClient.createMessage({
        conversation_id: conversationId,
        role: 'user',
        content,
      });
      setDraft('');
      await loadMessages(conversationId);
    } catch (err) {
      setActionError(
        `${errorMessage(err, 'Failed to send message')} (Your message was not saved; it is still in the box below.)`
      );
      clearBusy('send');
      return;
    }

    const controller = new AbortController();
    streamAbort.current = controller;
    setStreamingText('');
    let partial = '';
    try {
      // The stream endpoint does not persist; the user message is
      // saved above, the completed reply is saved below.
      const reply = await apiClient.streamChat(
        { conversation_id: conversationId, role: 'user', content },
        (delta) => {
          partial += delta;
          setStreamingText(partial);
        },
        { signal: controller.signal }
      );
      if (reply) {
        await apiClient.createMessage({
          conversation_id: conversationId,
          role: 'assistant',
          content: reply,
        });
      }
      setStreamingText(null);
      await loadMessages(conversationId);
    } catch (err) {
      const stopped = isAbortError(err);
      // Preserve a partial reply: try to save it; if that fails, keep
      // it on screen and say plainly that it was not saved.
      let partialSaved = false;
      if (partial) {
        try {
          await apiClient.createMessage({
            conversation_id: conversationId,
            role: 'assistant',
            content: partial,
          });
          partialSaved = true;
        } catch {
          partialSaved = false;
        }
      }
      if (partialSaved) {
        setStreamingText(null);
        await loadMessages(conversationId);
      }
      // If not saved, streamingText stays visible (labelled below).
      if (stopped) {
        setNotice(
          partial
            ? partialSaved
              ? 'Stopped. The partial reply was saved.'
              : 'Stopped. The partial reply below could not be saved.'
            : 'Stopped. Your message was saved; no reply was generated.'
        );
      } else {
        setActionError(
          `${errorMessage(err, 'Chat failed')} (Your message was saved${
            partial
              ? partialSaved
                ? '; the partial reply was saved'
                : '; the partial reply below was not saved'
              : '; no reply was generated'
          }.)`
        );
        if (!partial) await loadMessages(conversationId);
      }
    } finally {
      if (streamAbort.current === controller) streamAbort.current = null;
      clearBusy('send');
    }
  };

  const stop = () => {
    streamAbort.current?.abort();
  };

  const streaming = busy === 'send' && streamingText !== null;

  return (
    <>
      <PageHeader
        title="Chat"
        description="Conversations with streaming replies. Replies need a configured AI provider."
      />
      {notice && (
        <p role="status" className="mb-4 text-sm text-green-700 dark:text-green-400">
          {notice}
        </p>
      )}
      {actionError && (
        <div className="mb-4">
          <ErrorState id="chat-action-error" title="Chat action failed" message={actionError} />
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
          {error && conversations === null && (
            <ErrorState
              title="Failed to load conversations"
              message={error}
              retryLabel="Retry loading conversations"
              onRetry={() => void loadConversations(true)}
            />
          )}
          {error && conversations !== null && (
            <p role="alert" className="mb-2 text-sm text-red-700 dark:text-red-300">
              Could not refresh conversations: {error}
            </p>
          )}
          {conversations?.length === 0 && (
            <p className="text-sm text-slate-600 dark:text-slate-400">
              No conversations yet. Create one to start chatting.
            </p>
          )}
          {conversations !== null && conversations.length > 0 && (
            <>
              <ul className="space-y-1" aria-label="Conversation list">
                {conversations.map((conversation) => (
                  <li key={conversation.id}>
                    <button
                      type="button"
                      onClick={() => setSelectedId(conversation.id)}
                      aria-current={conversation.id === selectedId ? 'true' : undefined}
                      aria-label={`Open conversation: ${conversation.title ?? 'Untitled conversation'}`}
                      className={`w-full text-left px-3 py-2.5 min-h-[40px] rounded-lg text-sm ${
                        conversation.id === selectedId
                          ? 'bg-primary-600 text-white'
                          : 'text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-700'
                      }`}
                    >
                      {conversation.title ?? 'Untitled conversation'}
                      <span className="block text-xs opacity-80">
                        {formatDate(conversation.updated_at)}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
              {conversationsHasMore && (
                <p className="mt-2 text-xs text-slate-600 dark:text-slate-400">
                  Showing the {CONVERSATION_LIMIT} most recent conversations.
                </p>
              )}
            </>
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
            <p className="text-sm text-slate-600 dark:text-slate-400 mb-4">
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
                  <span className="block text-xs font-semibold opacity-80 mb-1">
                    {message.role}
                  </span>
                  {message.content ?? ''}
                </div>
              </li>
            ))}
            {streamingText !== null && (
              <li className="text-left">
                <div
                  aria-live="polite"
                  aria-label={streaming ? 'Assistant reply, streaming' : 'Assistant partial reply'}
                  className="inline-block max-w-[85%] rounded-lg px-4 py-2 text-sm whitespace-pre-wrap bg-slate-100 dark:bg-slate-700 text-slate-900 dark:text-slate-100"
                >
                  <span className="block text-xs font-semibold opacity-80 mb-1">
                    {streaming ? 'assistant (streaming…)' : 'assistant (partial, not saved)'}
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
                  aria-describedby={actionError ? 'chat-action-error' : undefined}
                  className={inputClass}
                  placeholder="Type a message…"
                />
              </div>
              {streaming ? (
                <button type="button" onClick={stop} className={`${secondaryButtonClass} shrink-0`}>
                  Stop generating
                </button>
              ) : (
                <button
                  type="submit"
                  disabled={busy === 'send'}
                  className={`${primaryButtonClass} shrink-0`}
                >
                  {busy === 'send' ? 'Sending…' : 'Send'}
                </button>
              )}
              <button
                type="button"
                onClick={() => void loadMessages(selectedId)}
                aria-label="Refresh messages"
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
