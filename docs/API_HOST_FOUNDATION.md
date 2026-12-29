# API host foundation — API-01, API-03, API-04

Status: **In Progress — local host foundation and health routes implemented; authenticated domain routes and WebSocket remain open**
Branch: `feature/api-host-foundation`
Depends on: CORE-01..CORE-07 and SEC-03/SEC-06/SEC-07 architecture.

## Delivered

- FastAPI application factory under the optional `api` dependency extra.
- Versioned `/api/v1` liveness, readiness, and version endpoints.
- Lifecycle start/stop hooks wired to BackendLifecycle.
- API creation fails when disabled by configuration.
- Remote/non-loopback hosts are rejected until authenticated TLS peer transport is implemented.
- TrustedHost allowlist for loopback/test hosts.
- Exact CORS origin allowlist; wildcard origins and credentials are rejected.
- Request-size limit enforced from Content-Length and streamed request-body chunks.
- Request ID and security headers on responses, including rejected Origin/size requests.
- Interactive docs and OpenAPI routes disabled by default.

## Security boundary

- This app factory does not yet expose account/project/execution mutation routes.
- Health and version routes are local-only; they are not proof of authenticated remote access.
- The app accepts an injected TokenVerifier for event-ticket issuance; a concrete OAuth/provider verifier and general domain-route auth middleware remain open.
- API-02 adds a ticket-authenticated WebSocket event stream. Remote API hosting, TLS termination, peer pairing, and rate limiting are still not claimed complete.
- The host process must bind to the configured loopback address. Creating a FastAPI object does not itself open a socket.
- Allowed CORS origins must be explicit and controlled by the trusted host configuration.

## Verification

- 8 API host tests and combined 55-test suite pass in an isolated Python 3.13.5 workspace using branch source contents mirrored from GitHub.
- Editable install with optional `[api,test]` extras and Python compileall pass.
- Static analysis/type checking, Python 3.10, and platform runtime tests remain open.
