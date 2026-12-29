# MCP-02 — Google-managed Colab MCP client

Status: **Partial implementation — authenticated Streamable HTTP transport added; live Google verification pending**  
Task branch: `feature/google-colab-managed-mcp-client`  
Baseline: `develop` at `dbb1618f59be85f2e4dfad37d5f22f5dd7c609c4`

## Scope

This is an MCP **client** for Google's managed Colab MCP service. It does not host an MCP server, expose a public listener, start a Colab runtime as a server, or require QR pairing, WebRTC, Bluetooth, LAN discovery, a tunnel, Firebase, TURN, or a VPS.

Official endpoint: `https://colaboratory.googleapis.com/mcp`  
Required Google OAuth scope: `https://www.googleapis.com/auth/colaboratory`

## Implemented

- A platform-neutral `GoogleColabMcpClient` that sends JSON-RPC 2.0 `tools/list` and `tools/call` requests over HTTPS.
- Explicit account selection for every request; the platform token provider supplies a just-in-time Google access token for the Colab scope.
- The client does not persist or cache OAuth tokens and does not put them in logs or public errors.
- Endpoint allowlisting is strict: HTTPS, the official Google hostname, and the exact `/mcp` path.
- Redirects are disabled to prevent bearer-token forwarding to another host.
- Optional `x-goog-user-project` quota-project header.
- JSON and basic Server-Sent Events response parsing, request/response ID matching, bounded response size, and safe error mapping.
- Tool-name allowlist for the ten documented Colab MCP tools.

## Security and behavior constraints

- Google Colab OAuth tokens are not app MCP credentials. This client accepts only a token provider dedicated to the selected Google account and Colab scope.
- The client is a low-level provider adapter, not the app's authorization boundary. App-facing tools must still enforce SEC-03 account ownership, tool scopes, and exact-action approvals before invoking privileged operations.
- No automatic account switching or quota/enforcement bypass is implemented.
- Runtime creation and deletion are not automatically retried. Callers must honor Google's requestId/idempotency semantics and explicit user approval.
- Runtime connectionInfo contains short-lived secrets; callers must redact it from tool output, events, logs, traces, and diagnostics.

## Not yet verified / remaining

- Unit tests are authored but have not been executed in this GitHub-only editing session.
- Live OAuth against the existing Google Cloud clients and live `tools/list` / tool calls remain unverified.
- The existing Android Google Identity bridge must be wired to `ColabAccessTokenProvider`; no token is fabricated or loaded from a file.
- Quota-project configuration and Colab MCP enablement must be confirmed in the existing project `fourth-fact-515800-c7`; this change does not create projects or OAuth clients.
- MCP-01 app-specific MCP server using the official Python MCP SDK, app-issued MCP credentials, authorization/approval middleware, and client interoperability remain separate work.
- The client currently parses the first JSON-RPC data event in an SSE response; streaming notifications/progress and full Streamable HTTP session semantics are not implemented.

## Test plan

`tests/test_google_colab_mcp_client.py` covers endpoint allowlisting, explicit account and scope binding, request shape, tool allowlisting, SSE parsing, response-size limits, and provider-error redaction. Run with:

```bash
python -m unittest tests.test_google_colab_mcp_client -v
python -m compileall -q backend/colab_manager tests
```

No test result is claimed until these commands are actually executed.
