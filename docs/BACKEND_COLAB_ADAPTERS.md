# Backend Colab adapter boundary

## OAuth identity

The API host accepts a Bearer Google OpenID Connect ID token through the injectable TokenVerifier contract. GoogleOidcTokenVerifier validates RS256 using Google's published signing keys, validates issuer, audience, expiry, issue time, and signing-key ID, then delegates subject-to-application-principal mapping to an explicit resolver. The resolver is the authorization source of truth; token claims do not grant account IDs or application scopes. Configure only the existing registered OAuth audiences. The Colab OAuth access token is a separate credential and must never be used as the API identity token.

## Colab runtime API

GoogleColabRuntimeProvider uses the documented Colab v1beta REST API for runtime inventory, get, create (request-ID protected long-running operation), and delete. Tokens are requested from the host platform for the exact account on every API call and are not cached by this provider. Runtime creation requires a stable request ID. A polling timeout is ambiguous: reconcile the same operation/request ID before considering another create.

## Runtime proxy credentials

The runtime connection-info adapter fetches the short-lived proxy token from runtimes.get on demand. ColabRuntimeConnection hides the token from repr and is an ephemeral in-memory contract; it must not be persisted, logged, sent to clients, or included in observability payloads. Proxy URLs must use HTTPS and an allowed Google-owned host.

## Colab filesystem adapter

ColabDriveStorage implements the shared StorageProvider contract over the authenticated Jupyter contents/files endpoints. It refreshes runtime connection info for each operation, rejects path traversal, checks expiry and redirect host, and bounds in-memory uploads/downloads to 40 MiB. Downloads use the raw /files endpoint; metadata and writes use /api/contents. Parent directories must already exist. Resumable/chunked transfers, background transfer workers, and large-file streaming remain open.

## Verification boundary

Provider, lifecycle, Drive, API, and OIDC tests are present in the repository. They have not yet been executed in the current GitHub-only implementation session. Live Google OAuth, actual account-principal mapping, real Colab runtime creation/deletion, and Drive transfer acceptance must be verified before this backend increment can be considered complete.

## Composition root

`colab_manager.bootstrap.create_backend_runtime` wires the shared repositories, Google OIDC verifier, host-owned Colab access-token callback, Colab runtime provider, runtime lifecycle service, Drive storage/service, project source loader, local/Colab execution dispatcher, durable event journal, worker loop, and loopback FastAPI app. The host must inject the principal resolver, secure Colab access-token provider, project storage factory, and platform-local execution adapter. This avoids duplicating OAuth secrets or introducing a VPS. The worker loop is registered with BackendLifecycle and never requeues a running attempt after process restart.

Runtime IDs exposed by the REST API are the final resource-name segment; the Google provider converts them to the canonical `runtimes/{runtimeId}` resource name. Runtime proxy credentials remain ephemeral.

File uploads are bounded by the storage adapter to 40 MiB. The API request-body limit defaults to 1 MiB; a host that deliberately enables larger uploads must set `max_request_bytes` explicitly, never above the deployment's memory budget. Current transfers are buffered in memory and are not resumable.

## Multi-account identity and credentials

Google OIDC ID tokens authenticate the application actor. Migration v8 adds an account-link registry mapping one actor to multiple Google subjects while enforcing one actor owner per Google account. The account-link endpoint verifies a second Google ID token independently, requires a verified email, and stores only account metadata plus the link. DatabasePrincipalResolver rebuilds the principal's account set from these links and obtains scopes from a host-supplied policy resolver. Unlink first calls the platform credential-removal callback; if secure-store cleanup fails, the database link remains active. The backend never stores Google access or refresh tokens. The host must implement the OAuth PKCE/account authorization flow and secure-store read/remove callbacks.

API routes: POST /api/v1/accounts/link with an identity_token body; DELETE /api/v1/accounts/{account_id}. The token is never echoed or persisted. Linking is restricted by accounts:manage; unlink additionally requires account ownership and cannot remove the currently authenticated identity.

## Cancellation and restart recovery

The Jupyter adapter exposes the kernel interrupt endpoint. A running execution moves to CANCELLING only after the platform adapter accepts the interrupt; the worker records CANCELLED when the kernel reports interruption. If the transport ends ambiguously, the result is UNKNOWN. On worker-loop startup, persisted RUNNING/CANCELLING claims from a prior host process are marked UNKNOWN and their claim tokens are cleared; they are never requeued automatically. This recovery strategy currently assumes exactly one backend worker process per SQLite database. Multi-process worker leases and operator-driven UNKNOWN reconciliation are not implemented yet.

## Google Colab REST contract and OAuth scope

The adapter uses the documented Colab v1beta REST resources. Runtime specs are fetched from GET /v1beta/runtimespecs and only entries marked eligible may be submitted to POST /v1beta/runtimes. Runtime creation requires a UUIDv4 requestId for idempotency. The Runtime resource does not define a lifecycle state field; the adapter treats a listed resource with connectionInfo URL/token as ACTIVE and refreshes its short-lived proxy credentials with get_runtime before opening Jupyter. Runtime creation errors preserve RESOURCE_EXHAUSTED and FAILED_PRECONDITION classifications; neither is eligible for account failover.

The host's secure OAuth token provider must supply an access token with the full scope https://www.googleapis.com/auth/colaboratory for runtime inventory/lifecycle operations. The read-only scope https://www.googleapis.com/auth/colaboratory.readonly is insufficient for create/delete. Use the existing OAuth client configuration and request this scope incrementally; do not store the resulting access token in backend SQLite.

## Large file transfer endpoints

Use GET /api/v1/runtimes/{runtime_id}/file/stream for a streamed download and PUT /api/v1/runtimes/{runtime_id}/file/stream for a streamed upload. Upload bodies are spooled to a temporary file after 8 MiB, then sent to the Colab contents API in sequential 8 MiB chunks; the final chunk uses chunk=-1. The adapter uses HTTP Range for downloads and refreshes runtime proxy credentials for each range request. Both paths enforce a 2 GiB transfer cap. The buffered GET /file path remains capped at 40 MiB. Persistent resumable upload sessions across backend restarts and transfer-progress checkpoints remain open.
