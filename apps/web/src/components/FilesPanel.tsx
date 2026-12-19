'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

import type { RagStatusResponse, RetrieveResponse, StoredFileResponse } from '@omnexa/contracts';

import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  cardClass,
  errorMessage,
  formatBytes,
  formatDate,
  inputClass,
  labelClass,
  primaryButtonClass,
  secondaryButtonClass,
} from '@/components/ui';
import { apiClient } from '@/lib/api-client';

export function FilesPanel() {
  const [files, setFiles] = useState<StoredFileResponse[] | null>(null);
  const [rag, setRag] = useState<RagStatusResponse | null>(null);
  const [ragError, setRagError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<RetrieveResponse | null>(null);
  const [queryError, setQueryError] = useState<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      setFiles(await apiClient.listFiles());
    } catch (err) {
      setError(errorMessage(err, 'Failed to load files'));
    }
    try {
      setRag(await apiClient.ragStatus());
      setRagError(null);
    } catch (err) {
      setRag(null);
      setRagError(errorMessage(err, 'RAG status unavailable'));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const upload = async (e: React.FormEvent) => {
    e.preventDefault();
    const file = fileInput.current?.files?.[0];
    if (!file) {
      setActionError('Choose a file first.');
      return;
    }
    setBusy('upload');
    setActionError(null);
    setNotice(null);
    try {
      const stored = await apiClient.uploadFile(file);
      setNotice(
        `Uploaded ${stored.filename} (extraction: ${stored.extraction_status}). ` +
          'Index it to make it searchable.'
      );
      if (fileInput.current) fileInput.current.value = '';
      await load();
    } catch (err) {
      setActionError(errorMessage(err, 'Upload failed'));
    } finally {
      setBusy(null);
    }
  };

  const index = async (file: StoredFileResponse) => {
    setBusy(`index-${file.id}`);
    setActionError(null);
    setNotice(null);
    try {
      const result = await apiClient.indexFile(file.id);
      setNotice(
        `Indexed ${result.filename}: ${result.chunk_count} chunks` +
          (result.embedding_is_dev_fallback ? ' (dev fallback embeddings)' : '') +
          '.'
      );
      await load();
    } catch (err) {
      setActionError(errorMessage(err, 'Indexing failed'));
    } finally {
      setBusy(null);
    }
  };

  const remove = async (file: StoredFileResponse) => {
    setBusy(`delete-${file.id}`);
    setActionError(null);
    setNotice(null);
    try {
      await apiClient.deleteFile(file.id);
      setNotice(`Deleted ${file.filename}.`);
      await load();
    } catch (err) {
      setActionError(errorMessage(err, 'Delete failed'));
    } finally {
      setBusy(null);
    }
  };

  const search = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy('query');
    setQueryError(null);
    setResults(null);
    try {
      setResults(await apiClient.ragRetrieve({ query: query.trim(), top_k: 5 }));
    } catch (err) {
      setQueryError(errorMessage(err, 'Retrieval failed'));
    } finally {
      setBusy(null);
    }
  };

  return (
    <>
      <PageHeader
        title="Files & RAG"
        description="Upload documents, index them, and query them with citations."
      />

      <section aria-label="RAG status" className={`${cardClass} mb-6`}>
        <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-100">RAG status</h2>
        {rag ? (
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
            Embeddings: {rag.embedding_provider} / {rag.embedding_model}
            {rag.embedding_is_dev_fallback
              ? ' — development fallback embeddings (not a real model)'
              : ''}
            {' · '}Vector storage: {rag.vector_storage}
            {rag.pgvector_available ? ' (pgvector available)' : ' (pgvector not available)'}
            {' · '}Chunks: {rag.chunk_size_chars} chars, {rag.chunk_overlap_chars} overlap
          </p>
        ) : (
          <p className="mt-1 text-sm text-red-600 dark:text-red-400">
            RAG status unavailable{ragError ? `: ${ragError}` : ''}.
          </p>
        )}
      </section>

      {notice && (
        <p role="status" className="mb-4 text-sm text-green-700 dark:text-green-400">
          {notice}
        </p>
      )}
      {actionError && (
        <div className="mb-4">
          <ErrorState title="Action failed" message={actionError} />
        </div>
      )}

      <form onSubmit={(e) => void upload(e)} className={`${cardClass} mb-6 space-y-3`}>
        <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-100">Upload file</h2>
        <div>
          <label htmlFor="file-upload" className={labelClass}>
            File (txt, md, csv, json extract text; pdf/docx extraction may be unsupported)
          </label>
          <input id="file-upload" ref={fileInput} type="file" className={inputClass} />
        </div>
        <button type="submit" disabled={busy === 'upload'} className={primaryButtonClass}>
          {busy === 'upload' ? 'Uploading…' : 'Upload'}
        </button>
      </form>

      {files === null && !error && <LoadingState label="Loading files…" />}
      {error && (
        <ErrorState title="Failed to load files" message={error} onRetry={() => void load()} />
      )}
      {files?.length === 0 && (
        <EmptyState title="No files yet" hint="Upload a document to index and query it." />
      )}
      {files !== null && files.length > 0 && (
        <ul className="space-y-3 mb-8" aria-label="Files">
          {files.map((file) => (
            <li key={file.id} className={cardClass}>
              <div className="flex flex-wrap items-baseline gap-2">
                <h3 className="font-semibold text-slate-900 dark:text-slate-100 break-all">
                  {file.filename}
                </h3>
                <span className="text-xs text-slate-500 dark:text-slate-400">
                  {formatBytes(file.size_bytes)} · {file.status} · extraction:{' '}
                  {file.extraction_status} · {file.chunk_count} chunks
                  {file.indexed_at ? ` · indexed ${formatDate(file.indexed_at)}` : ' · not indexed'}
                </span>
              </div>
              {file.failure_reason && (
                <p className="mt-1 text-sm text-red-600 dark:text-red-400">{file.failure_reason}</p>
              )}
              <div className="mt-3 flex gap-2">
                <button
                  type="button"
                  disabled={busy === `index-${file.id}`}
                  onClick={() => void index(file)}
                  className={secondaryButtonClass}
                >
                  {busy === `index-${file.id}`
                    ? 'Indexing…'
                    : file.indexed_at
                      ? 'Re-index'
                      : 'Index for search'}
                </button>
                <button
                  type="button"
                  disabled={busy === `delete-${file.id}`}
                  onClick={() => void remove(file)}
                  className={secondaryButtonClass}
                >
                  Delete
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}

      <form onSubmit={(e) => void search(e)} className={`${cardClass} space-y-3`}>
        <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-100">
          Query your documents
        </h2>
        <div>
          <label htmlFor="rag-query" className={labelClass}>
            Question or keywords
          </label>
          <input
            id="rag-query"
            required
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className={inputClass}
            placeholder="What does the pricing doc say?"
          />
        </div>
        <button type="submit" disabled={busy === 'query'} className={primaryButtonClass}>
          {busy === 'query' ? 'Searching…' : 'Search'}
        </button>
        {queryError && <ErrorState title="Retrieval failed" message={queryError} />}
        {results?.results.length === 0 && (
          <p className="text-sm text-slate-500 dark:text-slate-400">
            No matching chunks. Index a file first, or try different words.
          </p>
        )}
        {results && results.results.length > 0 && (
          <ol className="space-y-4" aria-label="Retrieval results">
            {results.results.map((chunk) => (
              <li key={chunk.citation.chunk_id} className="border-l-4 border-primary-500 pl-4">
                <p className="text-sm text-slate-800 dark:text-slate-100 whitespace-pre-wrap">
                  {chunk.text}
                </p>
                <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                  Source: {chunk.citation.filename}, chunk {chunk.citation.chunk_index} (chars{' '}
                  {chunk.citation.char_start}–{chunk.citation.char_end}) · score{' '}
                  {chunk.score.toFixed(3)}
                </p>
              </li>
            ))}
          </ol>
        )}
        {results?.embedding_is_dev_fallback && (
          <p className="text-xs text-amber-600 dark:text-amber-400">
            Results used development fallback embeddings ({results.embedding_model}), not a real
            embedding model.
          </p>
        )}
      </form>
    </>
  );
}
