'use client';

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <html lang="en">
      <body
        style={{
          margin: 0,
          minHeight: '100vh',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          background: '#0f172a',
          color: '#f8fafc',
          fontFamily: 'system-ui, -apple-system, sans-serif',
          padding: 24,
          boxSizing: 'border-box',
        }}
      >
        <main style={{ textAlign: 'center' }}>
          <h1 style={{ fontSize: 28, margin: '0 0 8px' }}>OMNEXA</h1>
          <p style={{ color: '#cbd5e1', margin: '0 0 24px', lineHeight: 1.5 }}>
            Something went wrong loading the app{error.digest ? ` (ref ${error.digest})` : ''}.
          </p>
          <button
            type="button"
            onClick={reset}
            style={{
              background: '#0369a1',
              color: '#fff',
              border: 0,
              borderRadius: 10,
              padding: '12px 24px',
              minHeight: 44,
              fontSize: 16,
              fontWeight: 600,
              cursor: 'pointer',
            }}
          >
            Try again
          </button>
        </main>
      </body>
    </html>
  );
}
