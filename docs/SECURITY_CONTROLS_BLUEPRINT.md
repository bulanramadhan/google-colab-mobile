# Security Controls Blueprint — SEC-03 through SEC-12

Status: **Control contracts specified; SEC-03/SEC-08/SEC-10 have partial implementation evidence; all remaining control work stays open**  
Canonical baseline: `develop`  
Task branch: `docs/security-controls-blueprint`  
Prerequisites: SEC-01 threat model and owner risk review on `develop`; SEC-02 authentication architecture is specified in this baseline

This document turns the remaining Phase 1 security work items into implementation contracts. It is not evidence that any control exists in code. Each item remains open until implementation, negative tests, and review are recorded.

## Shared security invariants

1. Deny by default. Missing identity, policy, ownership, approval, or resource state means deny.
2. Every operation is attributed to an authenticated actor and an explicit resource owner.
3. Authentication credentials are not interchangeable: Google OAuth, app sessions, peer credentials, and app MCP credentials are separate.
4. Never persist provider access/refresh tokens in app databases, preferences, logs, traces, events, crash reports, or diagnostic archives.
5. Never transmit notebook source, project files, user output, or verbose diagnostics to an AI service without a separate just-in-time approval naming the data categories and recipient.
6. No hidden VPS, public listener, plaintext transport downgrade, quota bypass, or silent non-idempotent replay.
7. Mutations are authorized at execution time, not merely when a UI button or MCP tool is displayed.
8. Security events must be durable where possible, bounded, redacted, and attributable; logging failure must not silently authorize a denied operation.

## SEC-03 — Server-side authorization

### Policy model

Use capability-based authorization with role templates. Roles are convenience bundles, not the final decision. The authorization decision evaluates:

- actor: internal user, service, peer device, or AI client identity;
- authentication strength and session status;
- requested action and tool name;
- account, project, task, runtime, file, and event resource identifiers;
- resource owner and tenant/account boundary;
- current resource state and operation idempotency;
- explicit approval record and its expiry for sensitive actions;
- policy version and relevant environmental constraints.

Default roles:

| Role | Read | Manage own account/runtime | Project files | Execute code | Recovery | Admin policy |
|---|---:|---:|---:|---:|---:|---:|
| Owner | Yes | Yes | Own resources | With consent | With consent | Yes |
| Operator | Scoped | Scoped | Scoped | Explicit grant | Explicit grant | No |
| Observer | Scoped | No | Metadata only | No | No | No |
| AI client | Explicit tool allowlist | No by default | No by default | No by default | No by default | No |

Role names do not override resource ownership. Cross-account access requires an explicit grant and is denied by default. AI clients receive a separate principal and tool allowlist; they do not inherit the owner's unrestricted authority.

### Decision contract

The shared core exposes one policy decision point, conceptually:

`authorize(actor, action, resource, context) -> Allow | Deny(reason, policy_id)`

- Every service method that reads or mutates protected resources calls the decision point.
- API routes and MCP tools call service methods; they do not implement separate authorization logic. Initial v1 account/project/execution REST routes now delegate to the authorized local services; OAuth provider verification and remaining service coverage are open.
- The service re-checks authorization immediately before side effects.
- Resource IDs are resolved server-side; client-supplied owner/account IDs are never trusted without lookup.
- Batch operations authorize every item independently and fail closed on any unauthorized item unless an explicitly documented partial-result contract applies.
- Denials return safe public errors; detailed policy diagnostics go only to restricted security logs.

### Implementation evidence — partial

- `AuthorizationPolicy` now enforces required scopes and account ownership.
- `LocalAccountService`, `LocalProjectService`, and `LocalExecutionService` enforce authorization inside service methods, not only at the API boundary.
- Execution submission requires an idempotency key, persists it with a SHA-256 request fingerprint, returns the original record for an identical retry, and rejects reuse with a different request. Schema migrations v3/v4 add the unique key and fingerprint.
- Tests cover missing scopes, cross-account reads, project/account mismatch, foreign execution access, cancellation state, and idempotency conflicts.
- Not implemented: full role templates, explicit approval records, session-strength checks, AI/MCP tool allowlists, policy versioning, and per-item batch authorization.

### Required tests

Cross-account reads/writes, forged account IDs, stale approval, expired session, role escalation, unowned runtime, MCP tool outside allowlist, and authorization change between preview and execution.

## SEC-04 — Platform secret storage

Define a common `SecretStore` interface: `put(key, bytes, metadata)`, `get(key)`, `delete(key)`, `rotate(key)`, `availability()`. Values must be typed by purpose and owner; callers cannot enumerate or export all secrets.

| Platform | Required provider | Fallback |
|---|---|---|
| Android | Android Keystore-backed encryption; non-exportable key where supported | No plaintext fallback; fail closed |
| Windows | Credential Manager / DPAPI-backed facility | No plaintext fallback |
| macOS | Keychain | No plaintext fallback |
| Linux | Secret Service / libsecret | If unavailable, session-only operation or explicit user-selected secure alternative; never plaintext |
| Web | Server-held app session with HttpOnly Secure cookie | No browser localStorage/IndexedDB for credentials |
| CLI | OS credential helper | Session-only memory mode; never config-file plaintext |

- Encrypt local sensitive metadata with envelope encryption where appropriate; database encryption does not replace access control.
- Separate key material by purpose (app session, peer identity, MCP client, local encryption).
- Restrict backup/export; encrypted backups require a separate recovery key and documented rotation/recovery process.
- Redact key names if they reveal account identity or sensitive workflow details.
- Secure deletion is best-effort on flash storage; revoke/rotate credentials when deletion cannot be guaranteed.

## SEC-05 — App MCP credential lifecycle

- App MCP credentials are issued by the app's own authorization authority and are not Google OAuth tokens.
- Each client/device gets a distinct credential, immutable client ID, creation time, expiry, scopes, and revocation state.
- Prefer asymmetric client proof or short-lived opaque credentials with hashed-at-rest server records; never store raw bearer values in the audit database.
- Scopes are tool-specific and resource-scoped (e.g. `runtime.read`, `task.read`, `project.execute`, `file.write`, `recovery.approve`).
- Read-only scopes are separate from mutation scopes.
- Rotation creates a new credential, verifies use, then revokes the previous credential; support immediate emergency revocation.
- Show the secret only once at issuance. Store it in the platform SecretStore.
- Expired/revoked/unknown credentials fail closed. Do not silently downgrade to unauthenticated mode.
- MCP tool arguments are untrusted input; the adapter validates schema, resource ownership, policy, and approval at invocation time.
- Dangerous tools must declare exact side effect, target, and approval requirements in their metadata.

### Required tests

Credential replay, expired/revoked key, scope escalation, cross-client credential use, token interchange with Google API, and mutation call without a valid approval.

## SEC-06 — Local API hardening

- Android in-process calls are the default; no TCP listener is required for the embedded backend.
- If a local HTTP API is necessary, bind explicitly to loopback only (127.0.0.1 and/or ::1), never 0.0.0.0 or :: by default.
- Require an unpredictable per-process/session credential; loopback is not authentication.
- Validate Host and Origin; reject unexpected origins and DNS-rebinding patterns.
- Apply CSRF protection to cookie-authenticated state changes. Require appropriate SameSite cookies and Origin checks.
- CORS is deny-by-default with exact configured origins; never wildcard credentialed requests.
- Set request body, header, connection, concurrency, and execution time limits. Stream large data with bounded chunks and backpressure.
- Validate content types and schemas; reject unknown fields on security-sensitive requests.
- Rate-limit authentication, pairing, token issuance, and expensive operations.
- Disable directory listing, debug endpoints, stack traces, and permissive development defaults in production.
- Gracefully shut down listeners and revoke ephemeral local credentials when the backend exits.

## SEC-07 — Remote transport and peer identity

- HTTPS/WSS only; TLS 1.2 minimum, TLS 1.3 preferred. No plaintext downgrade.
- Verify certificate chains and hostnames. Do not disable validation to "fix" connectivity.
- Peer pairing requires an explicit out-of-band confirmation or equivalent user-mediated trust ceremony that displays the peer identity and verification code.
- Each peer has its own key pair and stable device identity. Revoke peers independently.
- Use mutual TLS or a reviewed challenge-response scheme bound to the peer public key. LAN presence, IP address, device name, or shared Wi-Fi is not identity.
- Requests include a timestamp, nonce, and request identifier. Reject expired timestamps, nonce reuse, and replayed mutation IDs.
- Sensitive mutations require idempotency keys and durable operation state; idempotency does not authorize the operation.
- NAT/CGNAT traversal is a mandatory connectivity requirement, not an accepted design limitation. Connection strategy must try, in order as appropriate: IPv6/global-address direct paths, ICE-style candidate gathering and authenticated hole punching using STUN, then an authenticated TURN-over-TLS relay on port 443 when direct connectivity fails. A pluggable coordinator now enforces direct → ICE → TURN/TLS-443 fallback and rejects unencrypted or unverified peer results. A Cloudflare Realtime TURN credential adapter now requests ephemeral ICE credentials and requires a TURN/TLS-443 URI. Secret-store integration, concrete transport, and real carrier tests remain open. Use a pluggable relay provider (including user-configured or approved managed relay); do not require a self-hosted VPS. Relay must forward end-to-end encrypted traffic, authenticate peer identities independently of the relay, enforce quotas/rate limits, and never expose plaintext credentials or payloads to the relay. Support reconnect, path migration, keepalives, and health diagnostics. Do not claim universal reachability: if all peers are offline or all direct and relay paths are blocked/unavailable, report a clear outage.
- Peer connection secrets are stored in SEC-04 stores and never copied into event payloads.

## SEC-08 — Secret and personal-data redaction

Create a central redaction library shared by application logs, traces, API errors, event journal, MCP responses, and diagnostic bundles.

### Implementation evidence — partial

- `EventRedactor` removes credential-shaped event fields, bearer strings, and common credential assignment strings before the SQLite event journal persists or streams them.
- Event payloads have bounded nesting, string lengths, item counts, and a maximum serialized size.
- Not integrated yet: application logs, traces, API error details, MCP responses, crash reports, or diagnostic bundles. User-content minimization and keyed HMAC fingerprints remain open.

### Mandatory secret classes

- Authorization headers, OAuth access/refresh/ID tokens, cookies, API keys, MCP credentials, peer private keys, signing secrets, passwords, and URL user-info.
- Runtime proxy credentials, signed URLs, notebook authentication headers, and environment variables whose names match a maintained sensitive-key registry.
- User content that is not needed for the event (notebook cells, source code, file contents, stdout/stderr, email, and personal identifiers).

### Rules

- Use structured logging with allowlisted fields; do not log arbitrary request/response objects.
- Redact before serialization and before persistence, not only in the UI.
- Prefer stable non-secret fingerprints for correlation; use keyed HMAC rather than raw values.
- Bound payload size, nesting, and retention. Strip control characters and guard against log injection.
- Exceptions exposed to clients contain safe messages and correlation IDs, never headers, tokens, full paths, or provider response dumps.
- Diagnostic export is minimized by default; source/user-content inclusion requires explicit approval and a clear recipient/data preview.
- Tests inject synthetic canary secrets into every sink and assert no raw canary survives.

## SEC-09 — File and execution isolation

### File operations

- Resolve paths against a canonical workspace root after normalization; reject absolute paths, traversal, symlink escapes, device files, and unexpected mount points.
- Use safe open patterns that avoid time-of-check/time-of-use races where supported.
- Enforce per-file and aggregate size limits, allowed file types where appropriate, and bounded upload/download streaming.
- Never trust archive member paths; reject traversal, symlinks, hard links, and decompression bombs.
- Delete/overwrite operations require explicit target confirmation and ownership authorization.
- Google Drive paths are remote identifiers, not local filesystem paths; validate them through the Drive adapter.

### Code execution

- Execution is a privileged capability. The UI and MCP tool must present the target runtime, account, project, working directory, and side effects before approval.
- User code runs with the permissions of its runtime; do not claim a sandbox unless an actual OS/container isolation boundary is enforced and tested.
- Separate app backend process privileges from notebook execution where possible. Do not pass backend session secrets or peer keys into notebook environment variables.
- Use dedicated working directories, bounded output, execution timeout, cancellation, and explicit network/file access policy where platform capabilities permit.
- Treat Colab notebooks as arbitrary code with access to resources visible to that runtime, including mounted Drive. Require clear consent before execution and before mounting Drive.
- Never auto-replay non-idempotent code after disconnect. Resume only from a verified checkpoint and explicit user approval.
- AI repair plans are proposals. Package installation, file mutation, shell execution, credential changes, and destructive operations require policy approval.

## SEC-10 — Append-only audit trail

- Emit security audit events for authentication, session creation/revocation, account linking/unlinking, authorization allow/deny, peer pairing/revocation, MCP credential lifecycle, approvals, file mutation, code execution, runtime lifecycle, recovery, and policy changes.
- Each event includes event ID, UTC timestamp, actor/principal, action, resource type/ID, outcome, reason code, correlation/trace ID, policy version, and redacted metadata.
- Never include raw credentials or user file contents.
- Persist to an append-only journal with monotonic sequence or hash chaining; protect the database and backup against ordinary application-level mutation.
- Audit storage failure must block high-risk mutations unless an explicitly reviewed emergency policy applies.
- Export/retention is bounded and user-controlled; do not transmit audit records to third parties by default.
- Distinguish operational logs (diagnostic, potentially sampled) from security audit records (durable, complete for defined events).

## SEC-11 — Dependency and supply-chain controls

- Pin direct dependencies and lock transitive versions for each supported runtime/platform.
- Verify hashes for downloaded toolchains and release artifacts; record source URL, version, digest, signer/provenance, and acquisition date.
- Use official package registries and upstream release channels; no opaque binary mirrors for security-critical artifacts.
- Review licenses, known vulnerabilities, abandoned packages, native-code provenance, and platform compatibility before adoption.
- Generate an SBOM for release artifacts and retain dependency/build provenance.
- Treat GitHub Actions as optional; the documented build must remain reproducible through the approved direct Colab/local workflow and must not depend on Actions auto-deploy.
- Preserve the existing Android package/signing identity and existing OAuth client registration. Enforce the SHA-19/SHA-26 signing identity checks in the build path; stop on missing/mismatched keystore.
- Never auto-generate replacement keystores, OAuth clients, or signing certificates.
- Review lockfile and checksum changes as security-sensitive diffs. Document any exception and expiry.

## SEC-12 — Executable security test suite

Build a test suite with deterministic local fakes and synthetic credentials. Live-provider tests are opt-in, use the existing OAuth clients, and must not require production secrets in CI.

| Test group | Minimum negative cases |
|---|---|
| Authentication | Invalid issuer/audience/signature/nonce/state, PKCE mismatch, replayed code, redirect mismatch, expired session |
| Authorization | Cross-account/project/task access, forged owner ID, role escalation, stale approval, unlisted MCP tool |
| Secret handling | Canary token in DB, preferences, logs, traces, errors, event journal, crash/diagnostic export |
| Transport | Plaintext downgrade, invalid cert, wrong peer identity, nonce replay, expired timestamp, restrictive NAT/CGNAT, symmetric NAT, UDP-blocked networks, relay outage/failover |
| Files | Traversal, symlink escape, archive traversal, oversized upload, decompression bomb |
| Execution | Missing consent, wrong runtime/account, timeout bypass, secret inherited by notebook, unsafe replay |
| MCP | Google token accepted as app token, app token accepted as Google token, scope escalation, mutation without approval |
| Supply chain | Lockfile drift, checksum mismatch, missing signing key, signing fingerprint mismatch, unpinned dependency |
| Recovery | duplicate recovery request, replayed checkpoint, non-idempotent task auto-replay, all peers offline, direct-path failure with relay fallback, relay failover and path migration |

### Test implementation policy

- Unit tests run without network and without live OAuth.
- Integration tests use fake identity providers, temporary databases, disposable directories, and local TLS test certificates.
- Live Google tests are manual/opt-in, use synthetic test accounts and existing configured clients, and record only redacted evidence.
- Device tests must be performed on supported Android versions; desktop platform tests must run on each claimed platform.
- No test may print secrets in assertion output or CI logs.
- A failing security test blocks the affected feature's merge.

### Implementation evidence — partial

- SQLite schema migration v2 adds a monotonic event cursor and indexed event journal.
- The event journal is append/read through its repository API and is used by the authenticated WebSocket replay path.
- Not implemented: database-level tamper resistance/hash chaining, complete security-event coverage, audit-write fail-closed gates for high-risk mutations, retention/backup policy, and independent audit export.

## Cross-item implementation sequence

1. SEC-03 authorization policy contracts and tests before API/MCP mutations.
2. SEC-04 secret-store interface before app sessions, peer keys, or MCP credential persistence.
3. SEC-08 redaction primitives before observability, audit, or diagnostics persist data.
4. SEC-10 audit events before high-impact mutation workflows.
5. SEC-06/07 transport and listener hardening before remote API or peer pairing.
6. SEC-05 app MCP credential lifecycle before enabling MCP tools.
7. SEC-09 file/execution policy before file mutation or code-execution MCP tools.
8. SEC-11 supply-chain checks alongside each new runtime/platform dependency.
9. SEC-12 tests grow with each control; do not defer all negative testing to the end.

## Phase 1 exit gate — prerequisites to feature implementation

The project may start the first feature implementation batch only after:

- [ ] SEC-01 threat model is present on `develop` and owner-reviewed, including explicit acceptance or revision of its three residual-risk assumptions.
- [ ] SEC-02 authentication architecture is present on `develop` and reviewed; existing OAuth/signing identity constraints are confirmed.
- [ ] SEC-03..SEC-12 contracts in this document are reviewed and mapped to the first feature's relevant controls.
- [ ] A first feature branch is created from the then-current `develop` HEAD.
- [ ] The first feature scope has a threat-model delta, authorization rules, secret/data-flow review, tests, and a rollback plan.
- [ ] Feature-specific security controls are implemented before exposing the relevant API/MCP capability.

This is a gate to **begin feature development**, not a claim that all SEC-01..SEC-12 implementation is complete. Security controls continue as part of feature work and no sensitive capability may ship before its owning controls and tests pass.

## Explicit non-claims

Application code now contains partial SEC-03 authorization/idempotency, SEC-08 event redaction, and SEC-10 event-journal primitives, each with isolated unit-test evidence recorded in the relevant feature PRs. These do not satisfy the complete control contracts. SEC-04/05/06/07/09/11/12 remain open or partially specified. No Android/device build, live OAuth flow, live Google Console verification, penetration test, or external security review was performed.
