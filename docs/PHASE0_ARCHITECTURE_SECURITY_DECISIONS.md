# Phase 0 Architecture Security Decisions

Status: **Remediation draft — pending independent review**
Date: 2026-12-29
Scope: PLAN-AUD-01 through PLAN-AUD-10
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
The browser is a public client. No Google client secret, Colab access token, runtime proxy credential, MCP token, or backend signing key is shipped to browser code or local storage.

Authentication is delegated to the existing Google OAuth Web client in the existing Google Cloud project. Use Authorization Code with PKCE (S256) where the selected Google flow supports it. Validate issuer, audience/client ID, signature, expiry, nonce, state, and exact redirect URI server-side. OAuth access tokens are held server-side in the platform credential store and are not returned to browser JavaScript.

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
2. **Same LAN:** explicitly paired peers connect over a private LAN address with authenticated TLS where feasible; discovery is opt-in and pairing is confirmed on both devices.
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

Branch protection is not currently enforced on this branch. The project policy for protected release branches is:
- Require pull-request review by a human project owner before merging to `main`.
- Require all relevant automated checks to pass when CI is available; CI is advisory for feature branches and is not an auto-deploy mechanism.
- Disallow force-push and deletion of `main`; require linear, reviewable history where repository settings permit.
- Feature branches may be updated directly by the authorized maintainer, but commits and diffs must be reviewed before merge.
- Signed commits are preferred; unsigned commits are not treated as cryptographically verified. Record this as a residual repository risk until signing and branch rules are configured.
- Do not claim branch protection is active until GitHub settings are queried and verified. Current observed state in the initial audit was unprotected and latest commit unsigned.

## 10. Capability and approval matrix (PLAN-AUD-10)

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

## 11. Cross-cutting threat cases and fail-closed rules

- Stolen/replayed peer or MCP token: revoke, expire, bind to audience/scope, enforce nonce/sequence and rate limits.
- Malicious notebook/log prompt injection: treat content as untrusted data; never let text inside output override system or user authorization policy.
- Cross-account ID substitution: derive account ownership server-side and reject mismatches.
- Path traversal/symlink escape: canonicalize paths under allowed roots and reject escape; no shell interpolation of user filenames.
- Runtime proxy credential leakage: redact at source and block inclusion in API/MCP/log payload schemas.
- Peer impersonation: mutual pairing confirmation, pinned peer identity, revocation, TLS validation.
- Storage exhaustion: bounded buffering, explicit degraded state, preserve security audit events preferentially without silently claiming complete telemetry.
- Partial recovery: idempotency key and durable checkpoint required; otherwise stop and request user decision.

## 12. Review status and limitations

These decisions remediate design gaps on paper only. They have not been implemented, tested against a running app, or validated in Google Cloud Console. PLAN-AUD-01..10 therefore remain **Remediated — Pending Review**, not Closed. A second reviewer must challenge assumptions, identify omissions, and verify consistency with the complete repository before the implementation gate can open.
