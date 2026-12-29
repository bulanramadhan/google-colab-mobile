# Phase 0 Architecture Security Decisions

Status: **Plan-level audit PASS — all 30 findings closed; implementation not started**
Date: 2026-12-29
Scope: PLAN-AUD-01 through PLAN-AUD-30
Rule: This document records design constraints only. It does not implement or authorize application features.

## 1. Android service boundary (PLAN-AUD-01)

### Decision
The Android application uses in-process service calls as the default boundary between Flutter/native UI and the embedded Python core. A loopback HTTP server is **not** started by default on Android.

A local HTTP listener may be considered only for a concrete integration requirement that cannot be met safely with the in-process bridge. Such a proposal must be separately threat-reviewed and must specify:
- bind exclusively to IPv4/IPv6 loopback; never wildcard interfaces;
- require a per-process random high-entropy session credential held only in process memory;
- reject requests without authentication, enforce strict method/path allowlists and bounded request/body/time limits;
- validate Origin/Host and reject browser-originated requests; CORS is not an authentication control;
- disable remote debugging and unauthenticated WebSocket upgrades;
- start only while the owning foreground service/process is active and stop on lifecycle termination;
- never expose OAuth access tokens, Colab proxy credentials, or MCP credentials to the listener;
- include negative tests for LAN reachability, unauthenticated calls, DNS rebinding/Host confusion, oversized payloads, and process restart.

Desktop may use a loopback API where a separately managed backend process is needed. Web always consumes a remote HTTPS API; it does not host the backend.

### Acceptance
- Android in-process path works without opening a TCP port.
- Any exception has an approved threat review and the controls above.
- Platform UI cannot bypass backend authorization by calling privileged native methods directly.

## 2. Web browser authentication and session flow (PLAN-AUD-02)

### Decision
The browser is an untrusted public user-agent. A backend-for-frontend (BFF), when deployed, is the confidential OAuth client using the existing Web OAuth registration. No Google client secret, Colab access token, runtime proxy credential, MCP token, or backend signing key is shipped to browser code or local storage.

Authentication is delegated to the existing Google OAuth Web client in the existing Google Cloud project. Use Authorization Code with transaction-specific PKCE S256 for the browser flow. Treat the browser as a public user agent and the existing Web OAuth client as a confidential server-side client when a backend performs code exchange; any client secret remains exclusively on that backend. PKCE remains mandatory as defense-in-depth for the authorization-code transaction. Validate issuer, audience/client ID, signature, expiry, nonce, state, and exact redirect URI server-side. OAuth access tokens are held server-side in the platform credential store and are not returned to browser JavaScript.

The backend issues its own opaque, short-lived session identifier in a Secure, HttpOnly, SameSite cookie over HTTPS. Rotate session ID after authentication and privilege changes. Enforce CSRF protection on state-changing cookie-authenticated requests using a synchronizer token or equivalent plus strict Origin checking. SameSite is defense-in-depth, not the sole CSRF control. Apply exact allowlisted origins; no wildcard credentialed CORS. Logout revokes the server-side session. Expiry, revocation, account unlinking, and suspicious reuse invalidate the session.

For a deployment without a trusted remote backend, Web UI is unsupported for remote access; use a local/native client. Do not expose a laptop/phone loopback server to the public internet as a workaround.

### Acceptance
- No secrets or provider tokens in browser storage, URLs, logs, or frontend bundles.
- State/nonce/PKCE and redirect URI checks are mandatory.
- Cookie flags, CSRF, Origin, CORS, rotation, logout, expiry, and revocation are tested.
- Cross-origin and cross-account requests fail closed.

## 3. Supported no-VPS network topologies (PLAN-AUD-03)

### Supported initial topologies
1. **Single device:** UI and backend communicate in-process or through loopback.
2. **Same LAN:** explicitly paired peers connect over a private LAN address using mandatory authenticated TLS (TLS 1.2+; TLS 1.3 preferred); discovery is opt-in and pairing is confirmed on both devices.
3. **Explicitly reachable endpoint:** a user-operated device may accept inbound connections only when the owner deliberately configures a reachable address, firewall rule, and TLS identity. This is advanced and off by default.
4. **Colab worker:** outbound connection to Colab/Jupyter services is initiated by the authorized client/peer. A Colab-hosted MCP endpoint exists only while its runtime and network route exist.

### Explicitly unsupported / not promised
- Universal peer discovery or connectivity across arbitrary carrier NAT, CGNAT, symmetric NAT, enterprise firewalls, or blocked inbound ports.
- Automatic UPnP port mapping, hidden relay services, third-party tunneling, or VPS fallback.
- A browser or AI client reaching a peer that has no reachable route.
- Remote wake-up of an offline Android/Desktop device.

No-VPS means no always-on intermediary is assumed. When no direct route exists, remote control is unavailable; the UI must report the reason and offer local/LAN operation when possible. Do not silently add a relay or proxy.

### Acceptance
- Connection state distinguishes online, unreachable, authentication failure, and peer offline.
- Pairing is explicit, mutually authenticated, revocable, and bound to peer identity.
- No port forwarding or network exposure occurs without owner action.

## 4. Independent Colab recovery control plane (PLAN-AUD-04)

### Authority
A surviving Android/Desktop/CLI peer—not the Colab-hosted MCP process—owns recovery orchestration. It must have an active user-authorized Google identity context and obtain Colab API authorization through the supported existing Google identity flow. MCP credentials never substitute for Google account authorization.

### Recovery sequence
1. Detect loss using bounded health probes; classify as transient/unreachable/confirmed stopped only after retry window.
2. Persist incident and last acknowledged event/checkpoint outside Colab.
3. Verify peer identity, selected Google account, runtime owner, project/task association, and actor capabilities.
4. Attempt reconnect to the same runtime first; refresh only the same account's authorization.
5. If runtime is confirmed stopped, show eligible recovery choices. Creating replacement compute requires explicit user policy/approval and account quota/eligibility checks.
6. Bootstrap from pinned source revision and declared environment manifest; do not trust unreviewed runtime contents or logs as instructions.
7. Restore only durable files/checkpoints. Volatile kernel memory and unpersisted temporary files are unrecoverable.
8. Resume only tasks proven idempotent or explicitly approved after presenting side-effect risk. Never automatically replay arbitrary cells/scripts.
9. Reconnect MCP only after authenticated bootstrap and health verification. Record every action in the external incident journal.

### Failure behavior
- If the surviving peer lacks network route, valid account authorization, or ownership, recovery stops safely and reports the exact blocker.
- If all peers are offline, no immediate notification/recovery is possible.
- If account is suspended, quota-limited, or provider-enforced, do not switch accounts to evade restrictions.
- MCP availability is not a prerequisite for peer recovery; peer control logic must remain independent.

### Acceptance
A failure-state matrix covers Colab process exit, runtime deletion, expired credentials, lost network, account mismatch, quota restriction, partial bootstrap, and non-idempotent task. Each state has a fail-closed outcome.

## 5. Observability and checkpoint data lifecycle (PLAN-AUD-05)

### Data classes
- **Operational metadata:** event IDs, timestamps, component names, status, durations, correlation IDs.
- **Sensitive metadata:** account identifiers, project paths, resource IDs, peer IDs, environment details.
- **Secrets:** OAuth tokens, cookies, MCP credentials, Colab proxy credentials, private keys, authorization headers. Secrets must never enter observability storage.
- **User content:** source code, notebook cells, stdout/stderr, file names/content, diagnostic bundles. Treat as confidential user data.

### Controls
- Redact secrets before serialization, buffering, export, and exception formatting; defense-in-depth redaction at ingestion and export.
- Local journal/checkpoints are encrypted at rest using platform-managed keys where available. Never invent a plaintext fallback; if secure storage is unavailable, disable persistence of sensitive content and explain limitation.
- Each event has schema version, event ID, timestamp, source identity, correlation IDs, sequence number, and integrity linkage. Use append-only records with hash chaining for tamper evidence; do not claim this prevents an attacker with full device control from rewriting the entire store.
- Enforce bounded queues, disk quotas, backpressure, and explicit behavior on storage exhaustion. Never silently discard security events; surface degraded observability.
- Default retention: operational event metadata 30 days; verbose output and diagnostic payloads 7 days; checkpoints until task deletion or explicit expiry (maximum 30 days by default). User may configure shorter periods. Legal/backup retention limits must be documented before release.
- Deletion removes primary records and schedules deletion from managed exports/backups according to documented backup rotation. Explain that cryptographic erasure depends on key lifecycle and cannot erase copies exported by the user.
- Export requires explicit user action, scoped selection, secret scan, and confirmation; bundles are encrypted or user-protected before sharing.
- Offline buffering is bounded and encrypted; replay preserves original event IDs and sequence and deduplicates on ingest.

### Acceptance
Tests cover redaction, tampering detection, retention, deletion, quota exhaustion, offline replay, export authorization, and no-secret diagnostics.

## 6. Trust boundaries and data-flow inventory (PLAN-AUD-06)

### Trust zones
- **Z0 — User/device boundary:** local UI, OS, local files, user actions.
- **Z1 — Application boundary:** Flutter/native bridge and Python core; privileged operations require service authorization even when in-process.
- **Z2 — OS credential boundary:** Android Keystore, Windows Credential Manager, macOS Keychain, Linux Secret Service. Private keys and refreshable credentials remain here where supported.
- **Z3 — Google identity/provider boundary:** OAuth authorization and Colab API. Google-issued access tokens remain in the trusted native/backend credential path.
- **Z4 — Colab runtime boundary:** ephemeral VM, notebook kernel, filesystem, Jupyter endpoint and short-lived proxy credential. Treat runtime output and filesystem content as untrusted.
- **Z5 — Peer network boundary:** paired Android/Desktop/CLI peers; TLS and peer authentication required for remote links.
- **Z6 — MCP/AI client boundary:** external AI client and MCP transport. MCP receives only scoped MCP credentials and authorized tool results, never raw Google OAuth credentials.
- **Z7 — User-selected storage boundary:** Google Drive and local backup locations; files are user data, not trusted executable instructions.

### Credential/data flow
1. Google sign-in obtains provider authorization through the existing registered OAuth clients; validate client/package/signing identity. Store provider credentials only in supported secure credential facilities or provider-managed SDK state.
2. Backend session is a separate opaque session. It cannot be exchanged for Google OAuth or MCP credentials.
3. MCP token is independently generated, scoped to specific tools/resources, expires, and can be revoked. It cannot authorize Colab API calls directly.
4. Colab runtime proxy credentials are short-lived and scoped to runtime access. Keep in memory where possible; never persist in logs, events, notebook output, or MCP responses.
5. User source/notebook/output may flow to Colab only after explicit execution action; output returning from Colab is untrusted and must be escaped/sanitized before UI display or AI interpretation.
6. Drive operations use the selected account and explicit file scope. Drive files are not implicitly trusted code.
7. Peer messages are authenticated, replay-protected, size-limited, and authorized against actor/resource/operation before execution.
8. Diagnostics pass through redaction and data-classification filters before persistence or AI transmission.

### Diagram (logical)
```mermaid
flowchart LR
  UI[User UI / CLI] -->|in-process or loopback| CORE[Authorized Python Core]
  CORE -->|secure credential reference| VAULT[OS Credential Store]
  CORE -->|OAuth HTTPS| GOOGLE[Google Identity / Colab API]
  CORE -->|short-lived runtime channel| COLAB[Ephemeral Colab Runtime]
  CORE <-->|paired TLS peer channel| PEER[Independent Authorized Peer]
  PEER -->|scoped MCP HTTPS| MCP[MCP Adapter]
  MCP -->|tool policy| CORE
  CORE -->|redacted encrypted journal| JOURNAL[Local Durable Journal]
  CORE <-->|user-authorized files| DRIVE[Google Drive]
  AI[External AI Client] <-->|scoped MCP token; no Google token| MCP
```

## 7. README workflow consistency (PLAN-AUD-07)

The current README build/workflow section is now explicitly a policy note and prohibits legacy wrappers. Any old scripts or historical references elsewhere in the repository must be treated as legacy until separately audited; do not invoke them for current work. Current direct Python/native Colab flow remains subject to task-specific verification.

## 8. Existing Google Cloud OAuth and signing identity (PLAN-AUD-08)

The following are immutable compatibility inputs unless the project owner explicitly requests a migration:
- Google Cloud project: `fourth-fact-515800-c7`
- Android package: `com.bulanramadhan.googlecolabmanager`
- Android OAuth client: existing `Colab Manager Android`
- Web OAuth client: existing `Colab Manager Web`
- Existing Android signing SHA-1: `D4:61:2F:51:53:85:01:80:93:93:2D:AB:2F:CE:F5:95:FB:F3:59:6B`

Do not create replacement clients, regenerate keystores, or rotate signing identity as part of this plan. A build must calculate the certificate fingerprint of the actual signing key and compare it to the fixed registered fingerprint. A mismatch is a hard stop. The Web client ID is public configuration; its client secret, if one exists for a confidential server component, must remain server-side and out of source control. This document does not claim live Google Cloud Console verification.

## 9. Repository integrity and review policy (PLAN-AUD-09)

The repository policy is:
- Require explicit human owner review of the complete diff and verification evidence before any merge to `main`.
- Do not merge this feature branch to `main` as part of the current audit/remediation workflow.
- Require signed commits where the GitHub integration and developer environment support them; the current GitHub integration creates unsigned commits, so do not claim cryptographic signature verification.
- Disallow force-push and deletion of `main`; require linear, reviewable history where repository settings permit.
- CI checks may be used when available, but no GitHub Actions auto-deploy workflow is required or authorized.
- Repository state was queried during this review: both `main` and `mcp-server-colab` report `protected=false`, and the repository ruleset list is empty. The integration cannot create branch-protection rulesets. This is a known governance limitation, not a hidden claim of enforcement.
- The owner has authorized direct commits to the feature branch for this work. The assistant must not merge to `main`; owner review remains a manual precondition.



## 10. MCP HTTP authorization interoperability

For an HTTP-based MCP server, pin and follow the current MCP Authorization specification (reviewed baseline: 2026-07-28) rather than inventing a parallel bearer-token convention. Re-evaluate this baseline when the MCP protocol version changes. Treat the MCP server as a protected resource server with an explicit resource/audience identity. Validate token issuer, audience/resource, expiry, scope, and client binding where supported; reject tokens issued for a different API or MCP server. Never accept a Google OAuth access token as an MCP credential or forward an MCP token to Google APIs. Implement OAuth 2.0 Protected Resource Metadata (RFC 9728) and Authorization Server Metadata (RFC 8414) as required by the selected MCP version; use Resource Indicators (RFC 8707) and validate the exact MCP resource audience. Discovery metadata must be served over HTTPS and must not cause the MCP server to trust arbitrary URLs supplied by an untrusted client. Validate the Origin header on every incoming Streamable HTTP connection and reject invalid origins with 403; enforce request size, rate, and timeout limits. Use separate per-user/per-client grants, revocation, and tool-level authorization in addition to transport authentication.

The protocol transport authorization layer does not replace the project's actor/account/project/task/resource authorization checks or explicit approval for high-impact mutations.

## 11. Capability and approval matrix (PLAN-AUD-10)

| Actor | Read status/logs | Read user files | Execute code | Create/delete runtime | Repair environment | Manage credentials |
|---|---|---|---|---|---|---|
| Local UI / owner | Own scope | Explicitly selected | Explicit user action | Explicit user action | Approve each mutation policy | Via OS/provider flow |
| Python Core | Authorized scope only | Authorized paths only | Only delegated task capability | Only delegated account/runtime capability | Policy-gated; high impact requires approval | References only; no secret disclosure |
| CLI | Same as owner via authenticated local session | Explicit path/scope | Explicit command/confirmation | Explicit command/confirmation | Explicit confirmation | OS credential helper only |
| Paired peer watchdog | Health/incident metadata | No by default | No | Recovery proposal only; create runtime only with approval | No | No direct credential export |
| MCP read-only tools | Scoped status/log subset | No by default | No | No | No | No |
| MCP mutation tools | Only explicitly granted | Per-tool and per-path | Per-tool, explicit approval for high impact | Explicit approval | Explicit approval | Cannot read/export provider secrets |
| External AI client | MCP tool result only | No direct access | Never implicit; tool/policy mediated | Never implicit | Propose by default; execute only approved policy | No |

### Mandatory authorization tuple
Every privileged operation must be authorized against:
`(actor_id, account_id, project_id, task_id, resource_id, operation, scope, expiry, approval_id)`.
Not every field applies to every operation; omitted dimensions must be explicitly marked not applicable, never silently wildcarded. Deny by default. The core rechecks authorization at execution time, not only when a UI button is rendered.

## 12. Cross-cutting threat cases and fail-closed rules

- Stolen/replayed peer or MCP token: revoke, expire, bind to audience/scope, enforce nonce/sequence and rate limits.
- Malicious notebook/log prompt injection: treat content as untrusted data; never let text inside output override system or user authorization policy.
- Cross-account ID substitution: derive account ownership server-side and reject mismatches.
- Path traversal/symlink escape: canonicalize paths under allowed roots and reject escape; no shell interpolation of user filenames.
- Runtime proxy credential leakage: redact at source and block inclusion in API/MCP/log payload schemas.
- Peer impersonation: mutual pairing confirmation, pinned peer identity, revocation, TLS validation.
- Storage exhaustion: bounded buffering, explicit degraded state, preserve security audit events preferentially without silently claiming complete telemetry.
- Partial recovery: idempotency key and durable checkpoint required; otherwise stop and request user decision.


## 13. Execution trust boundary and local code execution (PLAN-AUD-11)

The current Android local Python runner is not a sandbox: code executes in the app process with the app's granted permissions. The product must not imply that project execution is isolated or safe for untrusted repositories.

Before any new execution/AI feature is authorized:
- Treat every imported, cloned, downloaded, edited, or AI-generated script/notebook as untrusted until the user explicitly chooses to run it.
- Display the execution target, project identity, file identity, and relevant permissions before first run and whenever the target/permission scope changes.
- Define separate policies for Android-local and Colab execution; never assume a Colab VM is a security sandbox for user data mounted into it.
- Inventory access to app-private files, Android content providers, network, subprocesses, environment variables, mounted storage, and OS permissions.
- Evaluate OS-level isolation options and their actual enforcement on supported Android versions. If strong isolation cannot be demonstrated, retain a clear "same app permissions" warning and do not advertise sandboxing.
- Add tests for path escape, symlink escape, unauthorized file access, network access assumptions, resource exhaustion, cancellation, and malicious notebook metadata/output.
- Do not run code automatically as part of clone, pull, import, preview, diagnosis, repair planning, or recovery.

Required product policy:
- Local Android execution is a separate, explicit capability. It is disabled by default for newly imported projects until the user enables local execution for that project and confirms a per-run warning that code executes with the app's permissions.
- The confirmation must identify the project/source and explain that code may access app-readable files, network, and subprocess APIs available to the app. No "sandboxed" label is permitted.
- AI agents may inspect and propose changes in read-only mode, but may not invoke local execution or repair scripts without a separate, exact-action approval.
- Clone, pull, import, preview, diagnose, and recovery must never execute project code.
Acceptance: the security claim must match actual OS enforcement. A UI confirmation alone is informed consent, not a sandbox.

## 14. Colab execution and credential separation (PLAN-AUD-12)

A Colab runtime is a powerful execution environment, not an isolation boundary between trusted management code and arbitrary notebook code. Notebook code may access files and credentials exposed to the runtime, including mounted Drive content and runtime process/environment state.

Required design:
- Separate orchestration/control-plane credentials from the notebook execution context where the provider/runtime architecture permits.
- Never place MCP credentials, backend session signing keys, peer private keys, or unrelated Google account credentials in notebook variables, environment variables, files, or command arguments.
- Document that a runtime-scoped Jupyter/proxy credential is necessarily available to the trusted connection component and may be exposed if arbitrary code executes with equivalent process authority; do not claim otherwise.
- Mount Drive only for an explicit user-authorized task and only for the selected account/runtime; explain that notebook code can access the mounted content.
- Prefer task-scoped copies/directories and least-privilege Drive access; unmount/revoke access when the task ends where supported.
- Do not execute untrusted bootstrap/dependency install instructions before source and dependency verification.
- Record this residual risk prominently: code running with the same kernel/runtime authority can access that runtime's accessible data.

Required product policy:
- Colab code execution requires an explicit user-run action bound to the selected account, runtime, project, source revision, and task inputs.
- Drive mounting is off by default for an untrusted project. If the user enables it, show that notebook code can access the mounted Drive content and require separate confirmation before mounting.
- Prefer an ephemeral runtime without Drive mount for untrusted source. Never place MCP/backend/peer credentials or unrelated Google account credentials in notebook-visible state.
- AI diagnosis and recovery must not auto-run notebook code or mount Drive; user approval is required for each execution and mount operation.
Acceptance: a credential/data-flow matrix distinguishes control-plane secrets, runtime connection credentials, mounted user data, and notebook-visible state. Any residual exposure is explicitly accepted by the owner before execution features are expanded.

## 15. Peer transport cryptography and identity lifecycle (PLAN-AUD-13)

Every remote peer-to-peer connection MUST use authenticated encryption. "TLS where feasible" is not an acceptable fallback policy. Plaintext remote peer transport and silent downgrade are prohibited.

Specify before implementation:
- TLS 1.2+ (TLS 1.3 preferred) with certificate/peer identity validation; mutual TLS or an equivalent authenticated channel bound to an explicit paired identity.
- Out-of-band or QR/manual confirmation that compares a short authentication string on both devices; LAN discovery alone never enrolls a peer.
- Unique per-device keys, secure private-key storage, rotation, revocation, lost-device handling, and peer re-pairing.
- Request nonce/sequence, expiry, replay rejection, strict message size/rate/time limits, and audience binding.
- No self-signed certificate acceptance without pin/enrollment verification; no fallback to HTTP.
- Tests for MITM, downgrade, expired/revoked peer, replay, key replacement, and wrong-peer identity.

## 16. Recovery bootstrap integrity and supply chain (PLAN-AUD-14)

A branch name, tag name, notebook URL, or package version alone is not a verified recovery pin.

Recovery bootstrap must:
- Pin an immutable Git commit and preferably a tree/content digest.
- Verify the fetched source against a trusted expected digest or an approved signature/attestation whose trust root is provisioned independently of the downloaded source.
- Use dependency lockfiles with hashes for installable artifacts; reject unpinned direct URL/VCS dependencies unless separately approved.
- Record Python/runtime version, OS/ABI, package lock digest, bootstrap script digest, and artifact provenance in the checkpoint/incident journal.
- Fail closed on mismatch; never auto-run a "repair" that weakens verification or disables checks.
- Require explicit approval before running repository bootstrap code or installing dependencies with execution hooks.

Acceptance: a simulated tampered commit, lockfile, package artifact, or bootstrap script must prevent recovery from starting.

## 17. Canonical audit ID namespace and phase scope (PLAN-AUD-16, PLAN-AUD-18)

Use distinct prefixes for different registries:
- `PLAN-AUD-NN`: Phase 0 planning/audit findings.
- `SHA-NN`: security control requirements in the security register.
- `SEC-AUD-NN`: security audit findings (if later needed).
- `CORE/API/PLAT/...`: implementation roadmap work items.

Do not treat SHA register requirements as Phase 1 roadmap work-item IDs. The README must show the complete Phase 1 work-item IDs using their existing roadmap namespace, and link the separate SHA register by its current SHA-01..SHA-27 scope (the original register contained SHA-01..SHA-18). Do not renumber or repurpose existing identifiers.

Phase 0 gate scope is the proposed multi-platform backend, peer watchdog, AI debugging, recovery, and MCP plan. Existing Android/Colab functionality is a pre-existing baseline and is not re-certified by this document-only audit. No expansion, refactor, or new feature work on either baseline or planned components is authorized until the Phase 0 gate passes; this audit does not retroactively claim that existing baseline code is secure.

## 18. Browser OAuth transaction and session binding (PLAN-AUD-17)

Use the existing `Colab Manager Web` OAuth client; never create a replacement client. For a browser public-client flow, Authorization Code + PKCE S256 is mandatory.

The server must create a one-time login transaction before redirect:
- cryptographically random state, nonce, and PKCE verifier/challenge;
- persist transaction server-side with short expiry, browser/session binding, exact expected issuer/client ID, exact redirect URI, and one-time use state;
- validate state and nonce on callback; reject missing, mismatched, expired, replayed, or issuer-mix-up responses;
- exchange the authorization code server-side and validate issuer, audience, signature, expiry, authorized party where applicable, and nonce;
- enforce exact allowlisted HTTPS origins and redirect URIs configured on the existing OAuth client; no wildcard subdomains or open redirects;
- issue a new opaque session ID after login and privilege changes; set host-only Secure/HttpOnly/SameSite cookie with narrow Path and appropriate lifetime;
- invalidate the login transaction on success/failure and revoke server session on logout, expiry, account unlink, and security event;
- use CSRF tokens plus Origin validation for cookie-authenticated mutations; SameSite is additional protection, not the only control.

Do not assume the current OAuth client has these redirect/origin settings; they must be inspected before the Web client flow is enabled. This inspection must preserve existing registrations and only report mismatches; no client recreation or secret rotation is authorized by this plan.

## 19. Legacy wrapper retirement and roadmap consistency (PLAN-AUD-15)

The active operator workflow must not call `main.py`, `scripts/colab_manager.py`, `colab-manager.sh`, `colab exec`, or wrapper-based execution. Those files remain historical artifacts, but the user-facing `main.py` and `scripts/colab_manager.py` entrypoints now fail closed and cannot launch the legacy CLI workflow. Internal helper functions in the retired module are not supported APIs.

All documentation must label these entrypoints as retired/non-supported, including the older development roadmap. A direct Python entrypoint is not automatically approved merely because it is Python; it must be inspected and tied to the currently supported native Colab notebook workflow. Do not claim a verified replacement build command until it has been tested in the actual supported environment.


## 20. Review status and limitations

The internal adversarial second-pass plan review is complete. All PLAN-AUD-01..PLAN-AUD-30 findings are **Closed — Plan Audit**. The signing-guard scripts and retired wrapper entrypoints received narrowly scoped security hardening; the architecture decisions have not been implemented or tested against a running app and have not been validated in Google Cloud Console. This is a plan-level PASS, not a full source-code audit, penetration test, or runtime certification. Implementation preflight and per-feature Definition-of-Done checks remain mandatory.



## 21. Existing signing identity enforcement in build scripts (PLAN-AUD-19)

The repository's current build scripts do not satisfy the fixed-signing-identity policy. Both `scripts/build_android.py` and `scripts/build_android.sh` can generate a new debug keystore if their own configured Drive path does not contain one. They verify that the APK matches the keystore selected by that script, but do not compare the signing certificate against the already registered SHA-1 fingerprint.

The established canonical Drive keystore location is `/content/drive/MyDrive/colab-projects/google-colab-manager/keys/debug.keystore`. The current scripts instead use `/content/drive/MyDrive/colab-projects/google-colab-mobile/keystore/debug.keystore`. This path mismatch must not be resolved by copying, regenerating, or silently substituting a key.

Required remediation before any build is authorized:
- Use only the canonical existing keystore path and existing alias/credentials already established for the project.
- Never generate a debug keystore automatically. Missing, unreadable, or invalid canonical keystore is a hard failure requiring owner-led recovery of the existing key.
- Extract the actual certificate SHA-1 and compare it byte-for-byte (normalized case/colon formatting only) with the fixed registered fingerprint `D4:61:2F:51:53:85:01:80:93:93:2D:AB:2F:CE:F5:95:FB:F3:59:6B` before build.
- Verify the final APK certificate against that same fixed fingerprint, not merely against whichever keystore happened to be used.
- Do not create, delete, or replace Google OAuth clients, package IDs, or signing identities.

The Python and shell build scripts have been changed to require the canonical keystore and fail closed on a missing file or SHA-1 mismatch. Static review confirms the new guard logic and shell guard syntax; the complete build and actual keystore/APK fingerprint verification have not been run. The plan-level finding is Closed — Plan Audit. A controlled build must still prove that the actual existing keystore and final APK certificate match the registered fingerprint before any distributable APK is accepted.


## 22. External AI diagnostic data disclosure (PLAN-AUD-20)

External AI analysis is a separate data recipient and must not inherit permission merely because a local diagnostic agent can read an event or file. Permission to inspect a file is not permission to transmit it to an AI provider.

Default policy:
- Metadata-only diagnostics are permitted only within the already authorized task scope and must exclude secrets and unnecessary personal identifiers.
- Source code, notebook cells, user files, full stdout/stderr, Drive contents, and verbose diagnostic bundles are not sent to an external AI provider by default.
- Any transmission of user content requires a just-in-time, per-operation user approval that names the data categories, selected files/ranges, destination/provider, and purpose. Do not use blanket consent for all future projects/tasks.
- Apply field allowlists, data minimization, secret scanning/redaction, size limits, and a final preview before transmission. Treat AI output and provider-returned data as untrusted.
- Document provider retention, processing location, training/use policy, and deletion limitations based on verified provider terms; never assume zero retention or no training without evidence.
- Allow users to revoke future AI data sharing and record consent, scope, recipient, timestamp, and revocation in the audit journal without storing the transmitted secret/content itself.
- AI tool access to read project files and AI permission to transmit file contents are two independent capabilities.

Acceptance: tests prove that content is not transmitted without a matching, unexpired approval; revoked/expired approvals fail closed; redaction occurs before outbound serialization; and the audit trail records the data category and recipient.


## 23. Backend outbound network and SSRF boundary (PLAN-AUD-21)

Privileged backend/control-plane HTTP clients must not fetch arbitrary URLs supplied by Colab runtime data, notebook output, repositories, AI tool arguments, webhook fields, or user-controlled metadata.

- Use explicit per-integration destination allowlists (scheme, hostname, port, and path prefix where practical) for Google identity/API, Colab/Jupyter, GitHub, and other approved services.
- Reject URL userinfo, unsupported schemes, nonstandard ports, IP-literal destinations unless explicitly required, and redirects outside the original allowlist. Revalidate every redirect target.
- Resolve and validate all A/AAAA results; block loopback, private, link-local, multicast, reserved, and cloud metadata destinations. Defend against DNS rebinding and validate the connected peer address, not only the pre-resolution hostname.
- Do not allow untrusted data to choose OAuth issuer/authorization-server metadata, MCP Protected Resource Metadata, callback URLs, or credential-bearing endpoints. Trust roots and issuers are configuration, not tool arguments.
- Apply connection/read timeouts, response size limits, content-type checks, redirect limits, and egress audit events.
- Explicit user-run notebook code may have arbitrary internet egress if the provider runtime permits it; this is a separate, consented execution capability and must not be confused with privileged backend egress.

Acceptance: tests cover redirects to private IPs, DNS rebinding, IPv4/IPv6 literals, cloud metadata targets, encoded URL tricks, and malicious runtime-supplied URLs.

## 24. Operation approval binding and replay resistance (PLAN-AUD-22)

An approval is a narrowly scoped authorization for one exact operation, not a reusable "yes" flag.

Each approval record must bind a cryptographically unpredictable approval identifier to: actor, account, project, task, resource, operation, normalized argument digest, risk classification, creation time, expiry, and single-use state. The canonical digest must include all security-relevant parameters and selected targets. Any argument, target, account, or scope change invalidates the approval and requires a new user confirmation.

At execution time, the policy engine must atomically consume the approval, re-check current ownership/capabilities and task state, and reject expired, revoked, replayed, mismatched, or already-consumed approvals. A UI confirmation cannot authorize a later different action. The audit journal records the approval decision and resulting operation without copying secrets into the approval record.

Acceptance: regression tests prove replay fails, parameter mutation invalidates consent, cross-account reuse fails, expiry is enforced, and concurrent requests cannot consume one approval twice.

## 25. Local database, project file, and temporary data protection (PLAN-AUD-23)

The event-journal encryption policy does not automatically protect SQLite, project source files, imported repository content, staging archives, temporary build inputs, or desktop sidecar files.

Adopt this baseline data classification and storage policy:
- **Credentials and session secrets:** never store in SQLite, project files, logs, or ordinary preferences. Use the platform credential facility (Android Keystore-backed storage, Windows Credential Manager/DPAPI, macOS Keychain, or Linux Secret Service/libsecret). If no secure facility is available, do not persist the credential.
- **SQLite:** store only non-secret account identifiers/labels, task metadata, event cursors, and references. Do not store OAuth access/refresh tokens, MCP bearer tokens, Jupyter proxy credentials, or private keys. Application-level database encryption is not required for this non-secret baseline; if sensitive content is later added, require a separate encryption design before adding those fields.
- **Android project files:** use app-private storage by default. State clearly that app-private storage is not a sandbox against code running with the app's permissions and is protected only to the extent provided by the Android OS/device encryption.
- **Desktop project files:** use the user-selected project directory under the user's OS account. Do not silently copy source into shared/system directories. Recommend OS full-disk encryption; if unavailable, disclose that files are stored in the clear at the filesystem layer.
- **Temporary staging/build data:** create inside app-private or user-private temp directories with restrictive permissions (0600 files/0700 directories where supported); delete after success, failure, or cancellation. Never stage provider credentials or private keys.
- **Logs/checkpoints/backups:** apply the observability encryption and retention policy; exclude credentials entirely. Encrypt diagnostic/export bundles that contain account-linked or private project content, or require explicit user confirmation and warn when an export is unencrypted. Do not assume Google Drive backup is private merely because it is user-owned.
- **Unlocked/compromised device:** do not claim that OS encryption or app-private storage protects data from malware or code already running with the user's/app's authority.

Acceptance: tests inspect file permissions, temporary cleanup, backup/export protection, key-loss behavior, and unauthorized cross-user access assumptions. A platform that cannot provide the baseline secure credential store must disable credential persistence rather than falling back to plaintext.


## 26. Account unlink, logout, and provider-token revocation (PLAN-AUD-24)

Do not treat these as one operation:
- **Local sign-out:** clear the current UI/backend session without deleting the connected account record.
- **Backend session revocation:** invalidate the server-side session and associated refresh/session state.
- **Local credential-cache clearing:** remove provider-managed cached credentials through the supported platform SDK/credential API where applicable.
- **Account unlink:** remove the app's local account association and revoke all app-owned sessions/peer grants scoped to that account.
- **Provider-side revocation:** revoke the app's Google authorization only after explicit user choice and only through the supported provider revocation flow. This may affect other app capabilities and must be explained before confirmation.

The UI must state which operation is being performed and its consequences. Never claim that deleting local metadata revokes Google-wide authorization. Preserve audit records needed for security while minimizing retained account identifiers. If provider revocation is unavailable or fails, report that separately from successful local unlinking.

Acceptance: tests verify each operation independently, account A revocation does not affect account B, stale sessions fail, and UI text matches actual provider/local effects.

## 27. Durable task submission, idempotency, and cancellation state machine (PLAN-AUD-25)

Define a durable state machine at minimum: created, accepted, queued, running, cancel-requested, succeeded, failed, cancelled, interrupted, and outcome-unknown. State transitions must be monotonic and validated by the backend; clients must not infer completion from transport closure.

Every user submission carries a cryptographically random idempotency key bound to actor, account, project, task intent, source digest, and normalized inputs. The backend stores the key and resulting task identity durably before dispatch. Repeating the same request with the same key returns the existing task/result; changing source, arguments, account, or target requires a new key and explicit user intent.

When the client loses connection after submission and cannot determine whether execution started/completed, mark the outcome unknown and reconcile against the worker/task journal before offering another run. Cancellation is a request, not proof that side effects stopped; record acknowledged cancellation and any partial side effects. Concurrent submit/cancel/recovery transitions must be serialized or use compare-and-swap/version checks.

Never auto-retry a request whose outcome is unknown unless the operation is explicitly proven idempotent and its idempotency key is preserved. A manual "run again" is a new user intent with a new key and clear duplicate-side-effect warning when prior outcome remains unknown.

Acceptance: tests simulate duplicate submissions, timeout after acceptance, lost acknowledgements, concurrent retry, cancellation races, partial side effects, and process restart.

## 28. Web content security policy and untrusted rendering (PLAN-AUD-26)

The Web UI must assume all repository content, notebook cells/output, Colab stdout/stderr, filenames, diagnostic text, and AI-generated content is hostile. Render as text by default. If Markdown/HTML rendering is required, use a maintained sanitizer with a strict allowlist; remove scripts, event handlers, dangerous URL schemes, embedded objects, and unsafe SVG/MathML constructs.

Deploy a restrictive Content-Security-Policy with nonces/hashes for required scripts, no `unsafe-eval`, no broad `unsafe-inline`, and narrowly allowlisted connect/image/font sources. Add appropriate security headers (frame restrictions, MIME sniffing protection, referrer policy, and permissions policy). Do not load executable code from notebook output or repository files. Keep frontend dependencies pinned and reviewed.

Acceptance: tests cover stored/reflected XSS, malicious Markdown links, HTML attributes, SVG payloads, notebook outputs, DOM clobbering, and CSP violations; verify that rendered output cannot read session cookies or invoke privileged APIs.


## 29. Release APK signing identity consistency (PLAN-AUD-27)

The existing Android OAuth client and registered signing fingerprint are fixed compatibility inputs. A release build must not bypass the fingerprint check merely because it uses `android/key.properties` instead of the debug keystore.

- Verify the final APK signer certificate for every distributable build type, debug and release, against the fixed registered SHA-1. The Python and shell build scripts now perform this check before copying the APK into dist/ or publishing it to Drive.
- Fail the build before artifact publication if the certificate is missing, ambiguous, or mismatched. Static review of the guard snippets passed syntax checks; full controlled build verification remains outstanding.
- Do not add a new SHA-1 to Google Cloud Console, create a replacement OAuth client, or silently change the release signing key.
- If a distinct release signing identity is required in the future, stop and request an explicit owner-approved OAuth/signing migration; that migration is outside this plan.

Acceptance: tests cover debug/release signer match, missing signer, mismatched release key, and APK re-signing after verification. The checksum and artifact publication must occur only after signer validation succeeds.


## 30. Build-toolchain and Gradle distribution integrity (PLAN-AUD-28)

HTTPS transport alone does not prove that a downloaded toolchain archive is authentic or unmodified. The initial bootstrap downloaded Flutter and Android command-line tools without verifying a trusted digest, and the Gradle wrapper properties lacked `distributionSha256Sum`. The current remediation now pins Flutter 3.32.8 (`edada7c56edf4a183c1735310e123c7f923584f1`) and verifies its official Google release SHA-256 `c2c7d75f9be53f10f3fdba2f7e042b2ef0852cc088392b374bcec34c6204ed8c`; pins Android command-line tools 12.0 and verifies SHA-256 `2d2d50857e4eb553af5a6dc3ad507a17adf43d115264b1afc116f95c92e5e258` (cross-checked against independent reproducible-build/build-recipe records); and adds the Gradle 8.10.2 all-distribution SHA-256 `2ab88d6de2c23e6adae7363ae6e29cbdd2a709e992929b48b6530fd0c7133bd6` to `gradle-wrapper.properties`.

Before any build is authorized:
- Pin exact Flutter, Android command-line tools, platform/build-tools, NDK, Java, and Gradle versions in a reviewed toolchain manifest.
- Obtain expected SHA-256 digests or signed release metadata from the official publisher over an independently trusted channel; verify each archive before extraction or execution.
- Add Gradle `distributionSha256Sum` for the exact wrapper distribution and verify the wrapper JAR using the official Gradle 8.10.2 checksum `2db75c40782f5e8ba1fc278a5574bab070adccb2d21ca5a6e5ed840888448046` before execution.
- Fail closed when a digest is missing, mismatched, or cannot be verified. Never silently update a toolchain version or checksum from the downloaded artifact itself.
- Record toolchain version, archive digests, wrapper digest, dependency lock digest, and source commit in the build provenance record.
- Keep package manager signature verification enabled and review the trust root/metadata used by Android SDK Manager. The bootstrap now verifies the command-line tools archive digest and version before use, and rejects unsafe ZIP paths/symlinks.

Acceptance: tampered Flutter/Android/Gradle archives and wrapper JARs are rejected before execution; a clean build records the complete verified toolchain manifest. Controlled downloads/builds remain required before this finding can be closed.


## 31. Colab MCP endpoint publication and reconnect contract (PLAN-AUD-29)

Google provides a managed Colab remote MCP service with the global endpoint `https://colaboratory.googleapis.com/mcp`. The endpoint is hosted by Google, not inside the user's Colab VM, and exposes runtime/session management and code-execution tools. This removes the need to expose a custom HTTP server from a Colab runtime, use a port proxy, or operate a VPS.

Architecture decision:
- Use Google's managed Colab MCP endpoint for Colab runtime operations. Do not deploy a second custom MCP server inside the Colab runtime for the same runtime-control functions.
- Keep the project's app-specific MCP adapter separate. It runs as a local/desktop/CLI integration or another explicitly approved app component and calls the Google Colab MCP endpoint as an authenticated MCP client. It exposes only the app-specific observability, policy, approval, and recovery functions not already provided by Google's service.
- Reuse the existing Google Cloud project and existing `Colab Manager Web` OAuth client where the supported Google MCP OAuth flow permits. Do not create a new OAuth client, service account, or Cloud project as an automatic workaround. The user must authenticate to Google; no Google password or browser cookie is copied into the MCP client.
- The Colab product API must be enabled in the existing Google Cloud project, and project billing/required Service Usage permissions must be checked before use. Use the official service name from Google's current product documentation; do not create a replacement project. When authenticating with user credentials, include the `x-goog-user-project` header with the existing quota/billing project ID where Google's authentication guide requires it. Do not send that header unconditionally for workload/service-account identities. The selected MCP client must support an authentication method explicitly documented for this Colab endpoint (OAuth client ID/secret or Authorization bearer token, as supported). Google's remote MCP servers do not support Dynamic Client Registration or OAuth Client ID Metadata Documents, so configure a pre-existing client explicitly; do not assume automatic registration. If the existing Web client cannot be used without changing/replacing its registration, or the MCP host requires unsupported DCR, stop and request owner approval rather than creating a new client. Determine the exact OAuth scopes required by the Colab endpoint from its current documentation; request the minimum supported scope and block the integration if it requires broader Google Cloud access than the owner approves. Do not create a service account or agent identity by default; any workload identity requires separate owner approval and least-privilege review. Keep the existing Web OAuth client secret server-side in the app's secure configuration; do not paste it into an AI client's connector settings or send it to an external AI provider. Prefer the app adapter to use the existing user's short-lived bearer access token internally. Any direct-client flow that requires exposing the existing client secret needs separate explicit approval.
- Apply least privilege to the authenticated user/agent identity and only the IAM roles required by the Colab MCP service; never grant Owner/Editor for convenience. Use read-only tools first. Require separate approval for runtime creation, session deletion, runtime deletion, file writes, and code execution. Never call `delete_runtime` unless the user explicitly asks or a narrowly scoped recovery policy permits deletion of a runtime created by this app.
- Treat `get_runtime.connectionInfo.token` and every token returned by `list_runtimes` as short-lived runtime proxy secrets (expiry is provided in `connectionInfo.expireTime`, approximately one hour): keep them in memory only, never log/checkpoint/export/return them to AI, and refresh through the official tool when expired. For file transfer, use only the provider-issued `connectionInfo.url` with the `X-Colab-Runtime-Proxy-Token` header; validate the URL/host and every redirect, constrain paths to the authorized task workspace, keep each request under 50 MB, and use documented chunking for larger files. Do not send file bytes through MCP tool arguments or expose the proxy token to the model.
- For `create_runtime`, use a unique request UUID and reuse the identical request ID only to reattach after a timeout while creation is pending. For `execute_code`, use only an explicit `session` target (never the `runtime` target, which creates a new session and cannot safely reattach after timeout). Use one UUID executionId per operation; after DEADLINE_EXCEEDED/UNAVAILABLE, repeat the identical call with the same session and executionId to reattach. Once a result has been returned, never reuse that executionId because it starts execution again.
- Prefer explicit session IDs for stateful work. Serialize calls within a session because one session runs one call at a time; use separate sessions for parallel tasks. Cancellation can interrupt the session's active call, so do not share a session across independently cancellable tasks. Close only sessions opened by this app. `delete_session` aborts the session's running execution but does not delete files or stop the runtime. A runtime may remain available when the notebook MCP client reconnects.
- Google-managed Colab MCP remains reachable when a particular Colab runtime is stopped; the service can list existing runtimes and create/reuse one subject to Google quota and policy. It cannot bypass quota or usage restrictions, and multi-account fallback must not be used to evade enforcement.
- No local Colab port proxy, public tunnel, relay, or VPS is required for the official endpoint. If a target AI client cannot complete Google's documented authentication flow, that client is unsupported; do not weaken authentication.

Acceptance: configure the official endpoint from a clean MCP client using the existing OAuth registration; verify read-only discovery, least-privilege denial, runtime/session creation, executionId reattachment after timeout, token expiry refresh, and user-approved deletion. Confirm the service remains reachable after a runtime stops.


## 32. Policy enforcement for Google-managed Colab MCP tools (PLAN-AUD-30)

The Google-managed endpoint is an authenticated provider service, but its `execute_code`, runtime/session mutation, and file-transfer tools are privileged capabilities. A direct connection from an AI host can bypass this application's own authorization and approval policy unless the host or Google IAM enforces equivalent controls.

Required policy:
- The app-specific policy adapter is the default AI-facing gateway for privileged Colab operations. It authenticates the app actor and checks the full authorization tuple before forwarding a call to Google's endpoint.
- Default direct AI exposure is limited to non-sensitive discovery such as eligible runtime specs and subscription metadata. Do not expose raw `list_runtimes` or `get_runtime` responses directly: Google's responses can include `connectionInfo.token`, a short-lived runtime proxy credential. The app adapter may call these tools internally, but must validate that `connectionInfo.url` is the provider-issued HTTPS runtime proxy URL, restrict redirects/hostnames, keep the token in memory only, and strip the token and any other secret fields before returning sanitized runtime metadata to the AI. Runtime creation, raw runtime connection details, code execution, file upload/write, session deletion, and runtime deletion are privileged and disabled unless a per-tool policy enables them.
- `execute_code` requires exact-action approval bound to source digest, normalized code/input digest, runtime/session, actor/account/project/task, and a one-time executionId. A timeout reattachment may repeat only the identical request with the same executionId; after a result is returned, the ID must never be reused.
- File writes and downloads require scoped path/resource authorization and must not permit path escape or access to credentials. Runtime deletion requires an explicit user request and a separate destructive-action confirmation.
- If an AI client connects directly to Google's endpoint, it may use only read-only tools unless the host demonstrably enforces per-tool user confirmation and a least-privilege Google identity that cannot perform unapproved mutations. If those controls cannot be proven, direct AI connection is unsupported.
- Before returning code/output/files to an external AI provider, apply the data-sharing policy in PLAN-AUD-20. Permission to execute code does not automatically grant permission to transmit all output or file contents to an AI provider.
- Do not rely on Google OAuth login alone as the project's task-level authorization or approval record. Google identity establishes who is acting; the app policy adapter determines which project operation is allowed.

Acceptance: tests attempt direct unapproved code execution, file write, session deletion, runtime deletion, cross-account tool invocation, and output exfiltration; all must be denied by default. Approved operations must be scoped, logged, and single-use.

## Normative references used for this design review

- OAuth 2.0 Security Best Current Practice, RFC 9700: https://www.rfc-editor.org/rfc/rfc9700.html
- Google OAuth 2.0 for Web Server Applications: https://developers.google.com/identity/protocols/oauth2/web-server
- Model Context Protocol Authorization specification (HTTP transports, reviewed baseline 2026-07-28): https://modelcontextprotocol.org/specification/2026-07-28/basic/authorization
- Model Context Protocol Streamable HTTP transport: https://modelcontextprotocol.org/specification/2026-07-28/basic/transports
- Model Context Protocol authorization security considerations: https://modelcontextprotocol.org/specification/2026-07-28/basic/authorization/security-considerations
- Google Colab MCP reference: https://developers.google.com/colab/api/reference/mcp
- Google Cloud MCP authentication: https://docs.cloud.google.com/mcp/authenticate-mcp
- Google Cloud MCP server overview: https://docs.cloud.google.com/mcp/overview
- OWASP OAuth 2.0 Cheat Sheet: https://cheatsheetseries.owasp.org/cheatsheets/OAuth2_Cheat_Sheet.html

These references inform design requirements only; they do not prove that the existing OAuth client, redirect URIs, app code, or runtime is configured securely.


Toolchain checksum references:
- Flutter official release metadata: https://storage.googleapis.com/flutter_infra_release/releases/releases_linux.json
- Gradle 8.10.2 checksums: https://gradle.org/release-checksums/
- Android command-line tools checksum cross-check: https://github.com/obfusk/rbtlog and https://github.com/arm/neural-graphics-sdk-for-game-engines


## 33. Owner supersession — project-owned Colab MCP Server (2026-12-29)

**Status:** This section supersedes the hosting/endpoint selection in PLAN-AUD-29 and adapts PLAN-AUD-30. The earlier Phase 0 decision selected Google's managed Colab MCP endpoint and prohibited a runtime-hosted custom server. That selection does not reflect the owner's clarified product requirement and must not be used as the implementation target.

**Current owner direction:**
- Implement a custom, project-owned MCP Server inside the user's active Google Colab runtime.
- ChatGPT, Gemini, and other supported AI products are MCP clients of this custom server. The project is not merely implementing a client for Google's managed Colab MCP endpoint.
- The server calls the shared Python core and applies the project's own authentication, authorization, redaction, approval, and audit policies.
- Android Google Colab Manager owns account authorization, runtime selection, server bootstrap/health, and restart after runtime recovery/replacement.
- No VPS or always-on external server is assumed. When Colab stops, its hosted MCP server is unavailable; the Android Manager is the independent recovery control plane.

**Transport and security are still a blocking design gate, not an assumed implementation detail:**
- Before implementation is exposed to external AI clients, prove a supported, authenticated HTTPS ingress path from each target MCP client to the Colab-hosted process.
- Do not assume the Colab local proxy URL is externally reachable or accepted by ChatGPT/Gemini; do not expose Colab runtime proxy credentials, Google OAuth tokens, cookies, or notebook-visible secrets.
- Do not silently add a public tunnel, relay, VPS, replacement OAuth client, or credential-sharing workaround. Any such dependency requires a separate documented design and owner approval.
- If the no-VPS architecture cannot provide a compliant reachable HTTPS endpoint, record the limitation and present alternatives for owner decision; do not claim MCP connectivity is complete.
- Stopped-runtime recovery is performed by the independent Android Manager. A dead Colab-hosted MCP process cannot wake its own runtime.

**PLAN-AUD-30 policy requirements remain applicable** to the custom server: default-deny privileged tools, per-account/project/task/resource/operation authorization, read-only-first exposure, exact-action approval for code execution and mutations, idempotency/re-attachment safeguards, secret redaction, and durable audit records. Google-managed Colab MCP may be evaluated as an optional separate provider integration, but it is not the project's custom MCP Server.

The prior PLAN-AUD-29 plan audit remains evidence that the earlier design was reviewed; it is not evidence that the newly selected custom-server transport, deployment, OAuth, or runtime behavior has been implemented or audited.


## 34. Colab-hosted MCP acceptable-use and ingress gate

**Status:** Blocking verification gate; no hosting permission or public ingress is assumed.

The official Google Colab FAQ states that managed runtimes prohibit file hosting, media serving, or other web-service offerings not related to interactive compute with Colab. The official Google announcement for the Colab MCP Server describes installing the MCP process in the user's local environment (for example through `uvx`) and connecting an AI agent to a Colab notebook; it does not establish that a custom public MCP web service may be hosted inside a managed Colab runtime.

References reviewed 2026-12-29:
- https://research.google.com/colaboratory/faq.html
- https://developers.googleblog.com/announcing-the-colab-mcp-server-connect-any-ai-agent-to-google-colab/

Required action before implementation:
1. Obtain authoritative confirmation that this project's MCP Server, whose purpose is to control/observe interactive Colab compute, is permitted to run as a network-facing service in a managed Colab runtime. Do not infer permission merely because the server is compute-related.
2. Separately prove an authenticated HTTPS ingress mechanism reachable from each intended remote MCP client. A notebook-local process, localhost URL, or Colab runtime proxy URL is not proof of a public MCP endpoint.
3. If either condition fails, do not deploy the service inside managed Colab. Return to the owner with the exact constraint and alternatives; do not silently introduce a tunnel, relay, VPS, or another hosting provider.
4. Record current ChatGPT plan/workspace support and Gemini client transport/auth compatibility as separate client-side acceptance checks. Do not assume every ChatGPT plan can register custom remote MCP servers.

This gate qualifies the owner-directed target; it does not reverse the decision to build a project-owned MCP Server. It prevents implementation on a hosting model that may violate Colab restrictions or cannot be reached securely.
