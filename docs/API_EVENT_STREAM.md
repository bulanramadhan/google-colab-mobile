# API-02 — Authenticated event stream and reconnect cursors

Status: **In Progress — event journal, redaction, ticket auth, and WebSocket replay implemented**
Branch: `feature/api-event-stream`
Depends on: CORE-03 SQLite, SEC-05/SEC-08/SEC-10 contracts, and API-01 local host.

## Delivered

- SQLite schema migration v2 adds an indexed event journal with monotonic integer cursors.
- Structured event fields: event ID, timestamp, event type, severity, source ID, optional account ID, trace ID, and JSON payload.
- EventRedactor removes credential-shaped fields and bearer/credential assignment strings before persistence.
- Payloads are bounded to 16 KiB after redaction; nested values and strings are bounded.
- Account-scoped reads include only global events and events belonging to the authenticated principal's account IDs.
- HTTP ticket endpoint requires an injected TokenVerifier, valid Bearer token, and `events:read` scope.
- WebSocket upgrade consumes a 30-second, single-use ticket; only ticket hashes are retained.
- WebSocket replay accepts an integer cursor and sends subsequent authorized events; clients reconnect with the last received cursor.
- Browser WebSocket Origin is checked against the exact allowlist; untrusted origins close with 4403.
- Client ping receives pong; server emits periodic heartbeat with current cursor.

## Security and operational boundaries

- No concrete OAuth/Google token verifier is implemented; the host must inject a trusted TokenVerifier.
- The ticket store is process-local. Multiple API workers would require a shared, atomic ticket store before horizontal scaling.
- Tickets are short-lived and one-use, but appear in the WebSocket URL query; access logs must redact the ticket query parameter.
- Event redaction is defense-in-depth, not permission to log secrets or source/file contents. Producers must emit metadata only.
- Global events (account_id null) are visible to every authenticated event reader and must contain only non-sensitive system metadata.
- Polling uses a 500 ms journal interval; a push broker, backpressure policy, retention/compaction, and rate limiting remain future work.
- Event journal is not yet wired to all Android/Desktop/Web/CLI/Colab/MCP components. Metrics, spans, progress, and checkpoints remain separate observability work.
- No remote API hosting or TLS transport is enabled.

## Verification

- 7 event-journal/ticket tests and 8 API WebSocket tests pass.
- Combined CORE/API suite: 70 tests passed in an isolated Python 3.13.5 workspace using branch source contents mirrored from GitHub.
- Editable installation with optional `[api,test]` extras and Python compileall pass.
- Python 3.10, Android/Chaquopy, OAuth provider, and live network tests remain open.
