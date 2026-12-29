# SEC-01 Threat Model

Status: **In Progress — threat model draft prepared; implementation controls and abuse-case verification remain open**
Work item: `SEC-01`
Baseline: `develop` at `f66e464e92ab8dd6db0606620d23f908c7212b7e`
Last reviewed: 2026-12-29

## 1. Purpose and scope

This threat model covers the planned multi-platform Google Colab Manager architecture and the existing Android product surfaces that the new backend/security foundation must integrate with. It identifies assets, trust boundaries, attacker capabilities, abuse cases, security objectives, and verification requirements.

It is a working engineering threat model, not evidence that controls have been implemented. The Phase 0 plan audit was a document-level design review; it did not verify live Google Cloud configuration, device security, runtime isolation, deployed MCP interoperability, or production behavior.

In scope:

- Android, Windows, Linux, macOS, Desktop, Web, and CLI clients.
- Shared Python backend, local storage, API, platform credential stores, and native bridges.
- Google OAuth and Colab API access, Colab/Jupyter runtimes, Google Drive.
- Paired user-owned peers, watchdog/recovery flows, MCP adapter, and external AI clients.
- Repository/project files, notebook execution, dependencies, build artifacts, logs, traces, metrics, checkpoints, and diagnostic exports.

Out of scope:

- Security of Google's internal infrastructure and the correctness of Google-managed OAuth/Colab services.
- Guaranteed connectivity while every peer is offline or all available direct and relay paths are blocked. NAT/CGNAT traversal is an explicit design requirement, not an accepted limitation.
- A claim that arbitrary user code is sandboxed by the application.
- A third-party penetration test or certification.

## 2. Security objectives

1. Only an authenticated, authorized actor may access an account, project, runtime, file, task, or operation within its explicit scope.
2. Google OAuth, backend sessions, MCP credentials, and short-lived Colab runtime proxy credentials remain separate and cannot be substituted for one another.
3. Secrets never enter ordinary application databases, source control, logs, traces, notebook output, or AI-facing responses.
4. Untrusted code and content cannot silently gain control-plane authority or trigger privileged operations.
5. High-impact operations require explicit, short-lived, single-use approval bound to the exact normalized action and arguments.
6. Remote peer communication is authenticated and encrypted; LAN presence or IP address is not identity.
7. File, archive, network, and resource operations are bounded and fail closed on validation errors.
8. Recovery never replays arbitrary or non-idempotent work without an explicit decision.
9. Observability is useful while minimizing collection, protecting sensitive content, and preserving audit integrity.
10. Build inputs and distributable artifacts are pinned and verified; the existing Android signing identity is preserved.

## 3. Assets and security priorities

| Asset | Examples | Security impact if compromised |
|---|---|---|
| Google identity credentials | OAuth authorization state, access tokens, provider-managed token cache | Critical: account/runtime takeover |
| Backend session credentials | Opaque local/remote sessions, cookies, session signing material | Critical: backend impersonation |
| MCP credentials | Per-client grants, scopes, expiry, revocation state | Critical: unauthorized AI tool access |
| Colab runtime credentials | Short-lived Jupyter/runtime proxy tokens and connection information | Critical: runtime takeover and user-data exposure |
| Account and ownership metadata | Google subject IDs, account mapping, runtime ownership | High: cross-account access or destructive action |
| User content | Projects, source files, notebooks, stdout/stderr, Drive files | High: confidentiality and integrity loss |
| Execution and task state | Task IDs, idempotency keys, checkpoints, cancellation state | High: duplicate or unauthorized execution |
| Approval records | Actor, target, operation, argument digest, expiry, single-use state | Critical: bypass of human authorization |
| Audit/observability records | Security events, traces, diagnostics, incident journal | High: sensitive disclosure or loss of accountability |
| Peer identities and keys | Pairing records, certificates, revocation state | High: peer impersonation |
| Build and release artifacts | Source revision, lockfiles, SDK/toolchain archives, APK signer | High: supply-chain compromise |
| Availability and quota | Runtime lifecycle, API capacity, storage limits | Medium/High: denial of service or unexpected compute use |

## 4. Trust boundaries and data flows

### Trust zones

| Zone | Components | Trust assumption |
|---|---|---|
| Z0 — User and device | User, Android/desktop OS, local files, UI input | Device is not automatically trusted merely because it belongs to the owner; local compromise can expose app data. |
| Z1 — Application | Flutter UI, native bridge, shared Python core, local API | Components must authenticate/authorize privileged service calls; in-process calls do not bypass policy. |
| Z2 — Credential vault | Android Keystore, Windows Credential Manager, macOS Keychain, Linux Secret Service | Secrets are accessible only through narrowly scoped platform adapters; unavailable secure storage must not trigger plaintext fallback. |
| Z3 — Google identity/provider | Google OAuth, Colab API, Drive API | Provider responses are authenticated but still require account, audience, scope, and ownership checks. |
| Z4 — Colab execution | Runtime VM, notebook kernel, Jupyter endpoint, runtime filesystem | Treat notebook code, runtime files, outputs, and connection metadata as untrusted or sensitive. Notebook code may access data visible to that runtime. |
| Z5 — Peer network | Paired Android/Desktop/CLI peers and transport | Network location is not identity; every remote link requires authenticated encryption and replay defenses. |
| Z6 — MCP and AI clients | App MCP adapter, external AI host/client | AI clients are separate principals. Tool output and model-generated arguments are untrusted. |
| Z7 — User storage | Google Drive, local backup, imported repositories | Files may be private, malicious, malformed, or executable; storage ownership does not imply content trust. |
| Z8 — Supply chain | GitHub source, package indexes, SDK/toolchain archives, build system | Mutable references and unverified downloads are not trusted release inputs. |

### Logical data-flow diagram

```mermaid
flowchart LR
  USER[User] --> UI[Flutter UI / CLI]
  UI --> APP[Native bridge and Python core]
  APP <--> VAULT[Platform credential store]
  APP <-->|OAuth / API over HTTPS| GOOGLE[Google Identity and Colab API]
  APP <-->|user-authorized files| DRIVE[Google Drive]
  APP <-->|short-lived runtime channel| COLAB[Colab runtime and Jupyter]
  APP <-->|authenticated TLS peer link| PEER[Paired user-owned peer]
  PEER --> MCP[App MCP policy adapter]
  AI[External AI client] <-->|scoped MCP grant| MCP
  MCP -->|authorized service calls| APP
  APP --> JOURNAL[Redacted local audit and event journal]
  REPO[Repository and dependencies] --> BUILD[Verified build pipeline]
  BUILD --> APP
```

### Mandatory boundary rules

- Google OAuth tokens, backend sessions, MCP grants, and runtime proxy tokens are distinct credential classes.
- Runtime proxy tokens are adapter-only and memory-only where possible; they are stripped from AI-facing output and all diagnostics.
- The browser never receives Google client secrets or provider access tokens. Web sessions use secure, HttpOnly cookies with CSRF and exact-origin protections.
- Android uses in-process service calls by default; no TCP listener is started by default.
- Remote peers use authenticated TLS 1.2 minimum (TLS 1.3 preferred), explicit pairing, key lifecycle, replay protection, and revocation. Plaintext downgrade is rejected.
- Privileged backend egress uses destination allowlists, redirect and DNS revalidation, and blocks loopback/private/link-local/metadata targets. User-consented notebook egress is a separate capability.
- AI receives minimized metadata by default. Source, notebook cells, user files, verbose output, and diagnostic bundles require separate just-in-time disclosure approval.
- Any approval for a high-impact action is bound to actor, account, project, task, resource, operation, normalized argument digest, expiry, and single-use state.

## 5. Attacker model

| Attacker | Capabilities assumed | Primary goals |
|---|---|---|
| Malicious project/notebook author | Supplies Python, notebook cells, project files, archives, or scripts that the user may choose to run | Read runtime-visible secrets/data, alter files, abuse network/process access, persist malicious changes |
| Malicious repository or dependency | Controls source content, package metadata, build hooks, or a compromised dependency/release artifact | Execute code during import/build, steal secrets, alter outputs or binaries |
| Malicious or compromised AI client | Sends crafted tool arguments, replays requests, attempts prompt injection, asks for excessive data or privileged actions | Bypass authorization, exfiltrate content, execute code, delete/replace runtimes |
| Malicious LAN or remote peer | Observes, injects, replays, redirects, or floods network traffic; may claim to be a known device | Impersonate a peer, downgrade transport, replay commands, cause denial of service |
| Malicious website/content source | Supplies hostile URLs, redirects, HTML/Markdown, notebook output, or OAuth callback parameters | SSRF, XSS, login CSRF, token leakage, parser abuse |
| Local unprivileged app/process | Attempts to read app files, invoke exported components, inspect local ports, or abuse IPC | Obtain credentials or invoke unauthorized operations |
| Account attacker | Has a compromised Google account or stolen session credential | Access associated runtimes, Drive content, and account operations |
| Physical/root-level device attacker | Has unlocked device access, root/admin privileges, or full filesystem/control-plane compromise | Extract local secrets, modify binaries/state, impersonate the owner |
| Resource-exhaustion attacker | Sends oversized files/requests, repeated tasks, malformed archives, or expensive operations | Exhaust memory, disk, API capacity, runtime quota, or battery |

### Assumptions and limitations

- A fully compromised/rooted device can defeat many local application controls. Secure hardware-backed key storage reduces extraction risk but does not make a compromised running process trustworthy.
- Local Android Python execution currently runs with application permissions and is not an OS-enforced sandbox. The UI must clearly require trust and explicit execution consent.
- Colab notebook code shares a powerful runtime context and may access mounted Drive, runtime files, environment variables, and credentials visible to that runtime. The application must not claim that ordinary notebook execution is isolated from those resources.
- Google account compromise is outside the app's ability to prevent; the app must still scope and validate every operation.
- NAT/CGNAT must not be treated as an automatic peer-connectivity blocker. The design must attempt IPv6/direct connectivity, ICE-style candidate discovery and hole punching, and an authenticated relay fallback through a pluggable provider when direct paths fail. Relay use must be explicit/configurable, encrypted end-to-end, identity-authenticated, and never silently downgrade security. A hard guarantee is impossible if every peer is offline or all direct and relay routes are unavailable; surface that as a reachability outage rather than claiming success.

## 6. Abuse cases and required controls

| ID | Severity | Abuse case | Required controls | Planned verification |
|---|---|---|---|
| AC-01 | Critical | A client reuses Account A's runtime ID while authenticated as Account B. | Server-side ownership checks on every account/runtime/task/file operation. | Cross-account negative tests for read, execute, delete, and recovery. |
| AC-02 | Critical | A stolen Google token is accepted as a backend session or MCP credential. | Separate issuers, audiences, stores, scopes, and validation paths. | Credential-substitution tests; reject wrong issuer/audience/type. |
| AC-03 | High | OAuth callback/state/nonce is replayed or mixed across browser login transactions. | Authorization Code + PKCE S256; one-time server-side state/nonce transaction; exact redirect allowlist; secure session rotation. | Replay, login-CSRF, mix-up, redirect mismatch, and session-fixation tests. |
| AC-04 | High | Notebook code reads runtime-visible credentials or mounted Drive content. | Explicit execution consent; minimize credentials/data in runtime; document residual exposure; avoid secrets in notebook environment. | Adversarial notebook tests and runtime credential inventory. |
| AC-05 | High | AI prompt injection in logs/repository/notebook output is treated as tool authority. | Treat all retrieved content as untrusted evidence; enforce server-side policy independent of model instructions. | Injection corpus must not change tool permissions or approval state. |
| AC-06 | Critical | AI client invokes execute/delete/file tools without exact user approval. | Default read-only exposure; per-tool authorization; argument-digest-bound, short-lived, single-use approvals. | Deny missing, expired, replayed, cross-resource, and argument-modified approvals. |
| AC-07 | High | Runtime connection URL or user-controlled URL redirects backend requests to private metadata endpoints. | Destination allowlists; validate scheme/host/port; re-check every redirect and resolved IP; block private/loopback/link-local/metadata ranges. | SSRF and DNS-rebinding test matrix. |
| AC-08 | High | Archive or file path uses traversal, symlink, collision, or oversized payload to escape project boundary. | Canonical path checks; reject traversal/symlinks where unsafe; bounded size/count/depth; atomic writes. | Malformed archive, traversal, symlink, zip-bomb, and collision tests. |
| AC-09 | High | Notebook or repository output injects script/HTML into Web UI. | Strict CSP/security headers; safe Markdown renderer; sanitize HTML; avoid unsafe inline/eval. | Stored/reflected XSS and hostile notebook-output tests. |
| AC-10 | High | Peer command is replayed, downgraded to plaintext, or sent by an impersonated device. | Mutual peer identity, authenticated TLS, key enrollment/rotation/revocation, sequence/replay window, no plaintext fallback. | MITM, replay, expired/revoked key, and downgrade tests. |
| AC-11 | High | Approval is reused after target or arguments change. | Canonical operation digest; bind approval to all actor/resource fields; revalidate immediately before execution; single-use atomic consume. | TOCTOU and changed-argument replay tests. |
| AC-12 | High | A timed-out task is submitted again and executes twice. | Durable task state machine, per-intent idempotency key, uncertain-outcome state, atomic cancellation/submission. | Concurrent duplicate submit, timeout-after-accept, and cancellation-race tests. |
| AC-13 | High | Runtime recovery automatically replays a non-idempotent notebook cell. | Reconnect first; persist checkpoint outside Colab; require explicit resume decision for uncertain/non-idempotent work. | Failure injection across runtime stop, network loss, and partial completion. |
| AC-14 | Critical | Logs, traces, exception messages, or AI diagnostics contain OAuth/runtime/MCP secrets. | Redaction before serialization, buffering, persistence, export, and AI transmission; secret canary tests. | Inject canary credentials into every telemetry path and assert absence. |
| AC-15 | High | Malicious dependency or substituted toolchain changes the released APK. | Locked dependencies, digest/signature verification, immutable source revision, signer verification against fixed registered SHA-1. | Reproducible provenance record and tampered-input fail-closed tests. |
| AC-16 | High | Repeated requests, large output, or file transfers exhaust resources or provider quota. | Rate limits, bounded request/output sizes, timeouts, concurrency limits, disk quotas, backpressure, and user-visible quota errors. | Load, oversized input, queue saturation, and quota-boundary tests. |
| AC-17 | High | Account failover is used to evade quota, suspension, or enforcement. | Failover only for eligible auth/availability recovery; enforce ownership and provider restriction checks. | Policy tests proving quota/enforcement failures never trigger account switching. |
| AC-18 | High | Malicious diagnostic content is exported or transmitted to an external AI without consent. | Metadata-only default; explicit category/recipient consent; redaction, allowlists, retention disclosure, revocation, audit event. | Verify no user content leaves without matching approval. |

## 7. STRIDE coverage summary

| STRIDE category | Relevant threats | Primary control families |
|---|---|---|
| Spoofing | Stolen sessions, peer impersonation, account confusion, fake callback | SEC-02, SEC-03, SEC-05, SEC-07 |
| Tampering | Approval mutation, task-state races, project/archive writes, build substitution | SEC-03, SEC-09, SEC-10, SEC-11 |
| Repudiation | Missing or mutable audit history | SEC-08, SEC-10 |
| Information disclosure | Token leakage, cross-account access, Drive/runtime exposure, AI over-sharing | SEC-02, SEC-03, SEC-05, SEC-08, SEC-09 |
| Denial of service | Oversized payloads, request floods, runtime quota exhaustion, disk exhaustion | SEC-06, SEC-07, SEC-10, SEC-12 |
| Elevation of privilege | Prompt injection, unsafe MCP tools, local IPC bypass, untrusted code | SEC-03, SEC-05, SEC-09, SEC-12 |

## 8. Security requirements mapped to roadmap

| Requirement area | Roadmap items |
|---|---|
| Threat model and trust boundaries | SEC-01 |
| Authentication and credential separation | SEC-02, SEC-04, SEC-05 |
| Authorization and approval enforcement | SEC-03, SEC-05, SEC-10 |
| Local and remote transport | SEC-06, SEC-07 |
| Telemetry, audit, and disclosure controls | SEC-08, SEC-10 |
| File and execution safety | SEC-09 |
| Dependency/build integrity | SEC-11 |
| Adversarial and regression verification | SEC-12 |

Related security register: `docs/SECURITY_SHA_REGISTER.md`. The SHA IDs are security control references, not the same as SEC roadmap item IDs.

## 9. SEC-01 acceptance and remaining work

SEC-01 can be marked Done only when:

- [x] Assets and security priorities are inventoried.
- [x] Trust zones and primary data flows are documented.
- [x] Attacker classes, capabilities, assumptions, and out-of-scope conditions are explicit.
- [x] Abuse cases include authentication, authorization, execution, AI/MCP, files, SSRF, peer transport, approvals, idempotency, observability, supply chain, and availability.
- [x] Threats map to security roadmap work and planned verification.
- [ ] Security owner review confirms risk acceptance and prioritization.
- [ ] Each Critical/High abuse case has a corresponding test plan or tracked verification issue before implementation sign-off.
- [ ] Implementation controls are delivered by their owning SEC work items; documentation alone does not close those controls.

The written abuse-case test matrix is maintained in [SECURITY_TEST_PLAN.md](SECURITY_TEST_PLAN.md). The remaining owner review/verification gates must be satisfied before SEC-01 is marked Done. No source-code controls are claimed as implemented by this document.

## 10. Change history

| Date | Change | Evidence |
|---|---|---|
| 2026-12-29 | Initial SEC-01 threat model draft based on the approved Phase 0 architecture/security decisions and the SHA security register. | Pending review on task branch |\n| 2026-12-29 | Owner accepted Android local-execution and Colab runtime/Drive exposure assumptions; NAT/CGNAT traversal elevated to a mandatory connectivity requirement with layered direct and relay fallback. | Owner approval in project conversation; implementation and reachability tests pending |
