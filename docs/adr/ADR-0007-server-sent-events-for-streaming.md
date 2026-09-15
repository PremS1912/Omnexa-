# ADR-0007 — Server-Sent Events for Streaming Model Output

**Status:** Accepted — M0

---

## Context

OMNEXA delivers streaming AI model output (chat replies, tool-call deltas, usage) to the browser in
real time. Two technologies can carry a real-time stream over HTTP: **Server-Sent Events (SSE)** and
**WebSocket**.

The streaming need is unidirectional: the server sends tokens to the client; the client sends
cancellation but not streaming data back.

## Decision

Model output is delivered as **Server-Sent Events over an ordinary HTTP response**.

SSE is chosen over WebSocket because:

- Streaming in OMNEXA is unidirectional.
- SSE survives standard proxies and load balancers; it reconnects natively; it requires no
  connection registry.
- SSE needs no protocol negotiation — a plain HTTP request is sufficient.
- WebSocket is reserved for genuinely bidirectional needs (Phase 15).

The server-side event types are typed and stable:

| Event | Payload |
|---|---|
| `start` | Message and conversation identifiers, resolved model role |
| `delta` | Incremental text fragment |
| `tool_call` | Tool name and arguments |
| `usage` | Token accounting once known |
| `done` | Terminal, with finish reason |
| `error` | A code from the standard taxonomy |

Rules:

- Nothing is buffered until completion — a stream that emits only at the end is not a stream.
- Exactly one terminal event (`done` or `error`) is emitted per stream.
- A client disconnect cancels the provider call and persists partial output marked as incomplete.
- A provider failure mid-stream emits an `error` event; the partial message is persisted and clearly
  marked.
- Retries do not occur after the first emitted delta.

## Consequences

**Positive:**

- Simpler infrastructure: no WebSocket connection registry, no heartbeat, no subprotocol negotiation.
- Works through standard HTTP proxies and CDNs without special configuration.
- Clients can use the standard `EventSource` browser API with built-in reconnection.
- Cancellation maps cleanly to client abort / connection close.

**Negative:**

- SSE is browser-focused; some non-browser clients may prefer WebSocket or HTTP/2 streaming. A
  future adapter could bridge this, but no need exists yet.
- SSE does not natively support client-to-server messages — cancellation is handled via HTTP
  connection termination rather than a structured protocol message.

## Alternatives considered

- **WebSocket.** Rejected for now — adds connection registry, heartbeat, and subprotocol complexity
  for a purely unidirectional use case. Reserved for Phase 15, which requires genuine bidirectionality.
- **HTTP/2 server push.** Rejected — poor browser support for server push of streaming content, and
  it does not solve the cancellation or partial-output requirements.
- **Long polling.** Rejected — latency and overhead are worse, and partial output is not possible.
