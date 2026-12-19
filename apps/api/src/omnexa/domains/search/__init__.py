"""Web search domain (Phase 11).

Provider-neutral search over a fixed-host REST adapter (Brave).
Fail closed: no provider, a real provider without its key, an unknown
provider, or the explicit fake provider in production all return 503 —
results are never fabricated on a production path.
"""
