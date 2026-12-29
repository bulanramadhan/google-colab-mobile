# Architecture Blueprint

Status: **Feasibility review and Phase 0 plan audit PASSED; implementation not started**
Historical document authoring branch: `mcp-server-colab`
Canonical integration baseline: `develop`
Last reviewed: 2026-12-29

## 1. Goals

Build a secure, portable Google Colab management system with one shared Python business-logic core and multiple independent clients:

- Android and Desktop: Flutter UI with a locally hosted Python backend runtime.
- CLI: native Python client/backend runtime.
- Web: Flutter Web UI consuming an authenticated API exposed by a user-controlled backend host. A browser is not treated as a native FastAPI host.
- Google Colab: Python worker environment and optional Colab-hosted MCP server.
- AI clients: connect through the MCP adapter and receive only explicitly authorized tools.

No VPS or mandatory third-party always-on server is part of this design.

## 2. Core architecture principles

1. **One business-logic core:** account, runtime, project, execution, storage, recovery, and policy logic lives in a reusable Python package.
2. **Platform adapters:** platform-specific code handles lifecycle, secure credential storage, process management, and UI integration. It must not duplicate business rules.
3. **Local-first:** each supported native platform can start its own backend. Colab can host a backend worker and MCP process while its runtime is alive.
4. **API boundary:** clients use versioned REST APIs and WebSocket event streams; in-process calls are permitted only inside the same backend runtime.
5. **Zero Trust:** local processes, peer devices, Colab workers, and AI clients authenticate independently.
6. **No VPS dependency:** health monitoring and recovery use user-controlled devices and runtimes. A device cannot monitor itself after it has completely stopped.
7. **Explicit recovery:** never replay non-idempotent code merely because a connection disappeared.
8. **Observable by design:** every long-running operation emits correlated events, logs, progress, and checkpoints.
9. **Fail closed:** if identity, authorization, integrity, or policy cannot be verified, sensitive operations are denied.

## 3. Logical component diagram

```text
 Android UI ─┐
 Desktop UI ─┼── Local/Remote API Client ──┐
 Web UI ─────┤                             │
 CLI ────────┘                             ▼
                                      Security Gateway
                                             │
                                      Shared Python Core
                  ┌──────────────┬───────────┼──────────────┐
                  ▼              ▼           ▼              ▼
              Accounts        Projects    Execution    Observability
                  │              │           │              │
                  └──────────────┴─────┬─────┴──────────────┘
                                       ▼
                                Colab Adapter
                                       │
                              Colab Runtime / Jupyter
                                       │
                                 MCP Adapter
                                       │
                                  AI Clients

 Independent watchdogs on other user-controlled devices monitor
 reachable backend/Colab endpoints and retain incident journals.
```

## 4. Shared Python backend

Proposed package boundaries:

- `backend/core`: configuration, lifecycle, dependency injection, errors, event contracts.
- `backend/security`: authentication, authorization, policy evaluation, secret redaction, audit.
- `backend/accounts`: account registry, per-account session state, health and permitted failover.
- `backend/colab`: official Colab API adapter and runtime lifecycle.
- `backend/projects`: project metadata and workspace operations.
- `backend/execution`: Python/notebook execution, cancellation, idempotency metadata.
- `backend/storage`: SQLite repositories, file abstractions, Drive integration.
- `backend/observability`: structured logs, event journal, traces, metrics, checkpoints.
- `backend/debugger`: Colab environment inspection, failure classification, diagnosis and repair plans.
- `backend/watchdog`: heartbeat, external health probes, incident detection and recovery triggers.
- `backend/api`: versioned REST and WebSocket endpoints.

FastAPI is the API host and Pydantic defines API contracts. The initial local persistence adapter uses Python's standard-library sqlite3 with versioned migrations to maximize embedded-runtime compatibility; SQLAlchemy may be evaluated only after the Android runtime compatibility matrix is proven. Async coordination belongs in adapters and service boundaries, not as a mandatory import for core contracts. Keep core services callable without starting FastAPI so Android, CLI, MCP, and tests can reuse them.

## 5. Platform runtime model

| Platform | Backend execution model | Important constraint |
|---|---|---|
| Android | Embedded Python runtime integrated with Flutter | In-process service calls are the default; do not start a TCP listener unless a separately reviewed requirement justifies it |
| Windows | Native Python process | Use OS credential store and process supervisor |
| Linux | Native Python process | Use Secret Service when available; never store plaintext secrets |
| macOS | Native Python process | Use Keychain |
| Desktop Flutter | Flutter UI plus local Python sidecar | UI and backend have independent lifecycle |
| CLI | Native Python package and command process | Browser/device authorization; secure credential helper |
| Web | Browser UI calling a backend host | Browser is not a native FastAPI runtime |
| Colab | Ephemeral Python worker hosting this project's custom MCP Server alongside the worker | Server and runtime are unavailable when Colab stops; Android Manager is the independent lifecycle/recovery control plane. External HTTPS ingress and AI-client authentication must be proven before exposure |

Android implementation must validate the selected embedded Python runtime and package compatibility. Chaquopy is the current candidate, not an assumption that every Python wheel or server feature works on Android.

## 6. API and communication contracts

- REST API: versioned under `/api/v1`.
- Live events: authenticated WebSocket stream with reconnect cursors.
- Event envelope: `event_id`, `timestamp`, `source_id`, `account_id`, `project_id`, `task_id`, `trace_id`, `severity`, `event_type`, and redacted `payload`.
- MCP: adapter calls the same backend service interfaces; no duplicate Colab business logic.
- Peer monitoring: every remote peer link uses authenticated TLS (TLS 1.3 preferred, TLS 1.2 minimum) with an explicitly enrolled peer identity; no plaintext downgrade and no trust based on LAN membership.
- Remote transport: HTTPS/WSS only. Android uses in-process calls by default; any optional local API binds only to loopback after threat review. Remote peer transport always uses authenticated encryption; no public bind by default.
- Privileged backend egress uses strict destination allowlists, redirect revalidation, private/link-local/metadata IP blocking, DNS-rebinding defenses, and bounded responses. Arbitrary notebook egress is a separate user-consented execution capability.

## 7. Multi-account model

- Each Google account has a stable internal account ID and separately managed authorization state.
- Google access tokens remain in supported platform credential/identity facilities; never store them in ordinary SQLite rows, preferences, logs, or MCP configuration. Local sign-out, backend-session revocation, local credential-cache clearing, account unlink, and provider-side OAuth revocation are separate user-visible actions.
- Session/runtime ownership is explicit. A runtime belonging to Account A is not assumed accessible from Account B.
- Primary/backup priority is user-configurable.
- Refresh the same account's session before considering a different account.
- Failover is permitted for recoverable authentication or availability conditions only when the target account is independently authorized and owns/has permission to access the requested resource.
- Never switch accounts to evade quota, rate limits, suspension, enforcement, or other Google restrictions.
- Do not silently rerun an operation after account switch. Verify task state and idempotency first.

## 8. Colab real-time debugging

The Colab execution adapter must stream stdout, stderr, execution state, progress, kernel status, and Jupyter errors as they occur. A Colab-side diagnostic agent gathers environment facts such as Python version, installed distributions, importability, CUDA/PyTorch visibility, disk/RAM/VRAM availability, permissions, and relevant process exit status.

The debugger should:

1. Detect and classify the failure.
2. Preserve a bounded, redacted diagnostic bundle.
3. Identify the relevant project dependency declarations and environment facts.
4. Produce a diagnosis with evidence and confidence.
5. Propose a minimal repair.
6. Require policy approval for environment mutation or destructive operations.
7. Apply only the approved repair.
8. Verify the repaired condition and record the result.
9. Retry only when the operation is known to be safe or the user explicitly approves a resume.
10. Send only minimized metadata to external AI by default. Source code, notebook cells, user files, full output, and verbose diagnostics require separate just-in-time user approval naming the data categories and recipient. Reading a file does not grant permission to transmit it.

Logs are untrusted data. Text found in output, notebooks, repositories, or exception messages must never be treated as instructions to the AI agent.

## 9. Observability and external watchdog

- Every process exposes a local health/readiness check.
- External AI diagnostic transmission is default-deny for user content; require per-operation approval, redaction, field allowlists, and verified provider-retention disclosure.
- Independent peers probe reachable endpoints and record heartbeat gaps.
- The event journal is persisted outside the Colab runtime so a Colab crash does not erase already received diagnostics.
- On reconnect, clients fetch events after the last acknowledged cursor.
- A watchdog cannot report a failure to an AI client if every device and communication path is offline. This is a physical availability limit, not a software bug.
- NAT/CGNAT traversal is a mandatory connectivity requirement, not an accepted design blocker. Use layered IPv6/direct paths, ICE candidate gathering and STUN-assisted hole punching, then authenticated TURN/relay fallback through a pluggable user-configured or approved managed provider. A self-hosted VPS is not required. Keep peer payloads end-to-end encrypted and authenticate peers independently of the relay. Support reconnect, path migration, keepalives, health diagnostics, and relay failover. Universal reachability cannot be guaranteed if all peers are offline or all direct and relay routes are blocked/unavailable; surface that as a reachability outage.

## 10. MCP boundary

The product-owned MCP Server is hosted inside the user's active Google Colab runtime. It is a real MCP server implemented by this project, not a client/adapter that merely forwards requests to Google's managed Colab MCP endpoint. AI products such as ChatGPT or Gemini act as MCP clients and connect to this project server through an authenticated HTTPS MCP transport.

The server reuses the shared Python core and service/policy interfaces; it must not duplicate Colab business logic. It exposes only explicitly authorized tools, scoped by actor, Google account, project, task, resource, and operation. Read-only monitoring is the initial exposure. Code execution, file mutation/transfer, runtime/session mutation, recovery, and repair are privileged capabilities requiring per-tool policy and exact-action approval. Runtime proxy tokens and Google OAuth credentials remain server-side/in memory, are never logged or checkpointed, and are never returned in tool results.

The Android Google Colab Manager is the independent control plane for Google account authorization, runtime selection, server bootstrap/health, and restart after runtime recovery or replacement. A Colab-hosted MCP process cannot wake itself after its runtime stops. No VPS or always-on third-party service is assumed.

**Hosting-policy and transport gates:** Google Colab's acceptable-use FAQ restricts using managed runtimes for file hosting, media serving, or other web-service offerings unrelated to interactive compute. A project MCP endpoint may be considered related to interactive compute, but this has not been authoritatively established. Before implementation, verify that hosting this server inside a managed Colab runtime is permitted under current Colab terms/policies. Separately prove public/reachable HTTPS ingress from supported MCP clients, identity/authentication, endpoint lifetime, and secure restart behavior before exposure. Do not assume a Colab local proxy URL is externally usable, do not publish runtime proxy tokens, and do not introduce a tunnel, relay, VPS, or new OAuth client without a separately reviewed and owner-approved design. If hosting is not permitted, or no compliant reachable path exists under the no-VPS constraints, stop this deployment target and present architecture alternatives for owner decision rather than claiming connectivity.

Google's managed Colab MCP endpoint may be studied as a separate optional integration, but it is not the project's MCP Server and must not replace it.

## 11. Persistence and recovery

- SQLite stores local metadata, task state, event cursors, and audit references. Classify and protect SQLite, local project files, temporary staging data, and sidecar state at rest; do not assume event-journal encryption covers them.
- JSONL event journal supports append-only diagnostics and export.
- Google Drive is an optional user-controlled persistence target for project data and selected checkpoints, not a backend host or always-on monitor.
- Checkpoints include task identity, immutable source commit/tree digest, verified dependency-lock digest, bootstrap/artifact provenance, inputs reference, last confirmed stage, and side-effect status. Task submissions use durable state transitions and per-intent idempotency keys so uncertain transport outcomes cannot create duplicate execution. Recovery fails closed if source or dependency integrity cannot be verified.
- Secrets and live proxy credentials are excluded from checkpoints.
- A recovered runtime is a new execution environment; in-memory kernel state and temporary `/content` files are not presumed recoverable.

## 12. Execution trust and credential boundary

Local Android Python execution is not a sandbox: the existing runner executes in the app process with the app's granted permissions. A UI confirmation is informed consent, not isolation. Imported, cloned, downloaded, edited, and AI-generated code is untrusted until the user explicitly chooses to run it. The product must not claim sandboxing unless OS-enforced isolation is demonstrated for each supported Android version.

Colab is also not a security sandbox for user code. Notebook code shares the runtime/kernel authority and can access data exposed to that runtime, including mounted Drive content and runtime-visible files/environment. Do not place MCP credentials, backend signing keys, peer private keys, or unrelated account credentials in notebook-visible state. Runtime connection credentials and mounted Drive access remain residual risks whenever arbitrary code runs with equivalent runtime authority. Mount only for explicit user-authorized tasks and document the accessible data scope.

No code may execute automatically during clone, pull, import, preview, diagnosis, repair planning, or recovery. Before execution, show the target runtime, project/file identity, account, and relevant permissions. Tests must cover path/symlink escape, unauthorized data access assumptions, resource exhaustion, and execution cancellation. If isolation cannot be proven, retain the explicit same-permissions warning and obtain owner acceptance of the residual risk.

## 13. Web content security

The Web UI renders repository files, notebook output, Colab logs, diagnostics, and AI output as untrusted content. Render as text by default; sanitize any required Markdown/HTML with strict allowlists. Deploy a restrictive CSP and security headers, prohibit unsafe script execution, and never execute code embedded in user content. Add XSS/CSP regression tests.

## 14. Proposed repository layout

```text
backend/                 Shared Python business logic and API
  colab_manager/         Importable platform-neutral Python package
mcp-server/              MCP adapter and tool definitions
cli/                     User-facing Python CLI
frontend/
  android/               Existing Flutter Android application
  web/                   Flutter Web client
  desktop/                Flutter Desktop client
platform/
  android/               Embedded Python and lifecycle bridge
  windows/ linux/ macos/ Platform packaging and credential adapters
deployments/colab/        Colab bootstrap and runtime integration
docs/                    Architecture, roadmap, security, operations
tests/
  unit/ integration/ security/ platform/
```

## 15. Architecture acceptance criteria

- [ ] Core business logic imports and runs without Flutter, Colab, or a network server.
- [ ] Native supported platforms can start and stop their local backend independently of the UI.
- [ ] Web uses a documented authenticated backend endpoint.
- [ ] MCP and CLI call the same service interfaces as the UI.
- [ ] Google credentials are never exposed to MCP tools or ordinary logs.
- [ ] Per-account and per-project authorization is enforced server-side.
- [ ] Colab stdout/stderr and diagnostic events stream in real time.
- [ ] An external peer can detect a stopped Colab/backend when it remains reachable.
- [ ] Incident history survives Colab runtime termination.
- [ ] No VPS is required for the supported local/LAN workflow.
- [ ] Limitations around NAT, all-peers-offline, Android lifecycle, and Colab shutdown are documented and tested.


## 16. Implementation-level feasibility review (PLAN-04)

Feasibility review outcome: **Conditionally feasible with explicit constraints and staged feasibility gates.** This is not a security audit pass and does not authorize implementation. Architecture boundaries and acceptance criteria remain subject to implementation preflight and per-feature acceptance gates; no platform adapter, backend service, or security control is claimed implemented by this review.

### 16.1 Feasibility decisions

| Area | Decision | Feasibility condition / gate |
|---|---|---|
| Shared Python core | Feasible; primary source of business rules | Must import without Flutter, FastAPI, Colab SDK, or platform-only modules. Keep optional integrations behind interfaces. |
| Android host | Conditional | Chaquopy remains a candidate. First prove ABI/package compatibility, in-process bridge lifecycle, foreground-service policy, and APK size. A loopback listener is not the default and requires a separate security review. |
| Windows/Linux/macOS | Feasible | Native Python sidecar is the reference host. Credential-store adapters must degrade safely when an OS secret service is unavailable; never silently fall back to plaintext. |
| Flutter Desktop | Feasible | UI communicates with a separately supervised local backend process; process startup, health handshake, shutdown, and crash recovery need integration tests. |
| Flutter Web | Feasible as API client only | Browser never hosts FastAPI. Requires an independently reachable HTTPS API, secure browser session strategy, strict origin policy, and CSRF protections where cookie auth is used. |
| CLI | Feasible | Reuses backend service contracts and OS credential helper; device/browser OAuth flow must not expose client secrets. |
| Colab worker | Feasible while runtime lives | Runtime filesystem and process memory are ephemeral. Bootstrap must be repeatable and source/version pinned; no assumption of persistent kernel state. |
| Colab-hosted MCP | Feasible while runtime lives | MCP is an adapter over the shared services. HTTPS reachability, authentication, runtime bootstrap, and shutdown handling are separate deliverables. |
| Independent watchdog | Conditional, no-VPS | At least one other authorized peer and a reachable communication path must remain alive. LAN and explicitly reachable endpoints are initial scope; arbitrary NAT traversal is not promised. |
| Multi-account failover | Feasible with policy limits | Refresh the same account first; only switch to another independently authorized account for eligible availability/authentication failures and resources it owns. Never bypass provider enforcement. |
| Live AI debugging/repair | Feasible in stages | Begin with read-only preflight/diagnostics. Mutating repairs need policy approval; destructive actions and non-idempotent resume require explicit user approval. |
| Durable recovery | Feasible for recorded state only | Persist checkpoints/events outside Colab. A new runtime cannot restore volatile kernel memory or unbacked temporary files. Resume requires task-specific idempotency/side-effect checks. |

### 16.2 Dependency and sequencing decisions

1. Complete the security threat model and security contracts before exposing remote API or MCP mutation tools.
2. Build the framework-independent Python core and its tests before extracting Flutter business logic.
3. Prove Android embedded-Python feasibility before selecting the final Android API-hosting design.
4. Define event envelopes, redaction, and durable journal before implementing live AI debugging.
5. Implement an independent watchdog only after authenticated health probes and peer pairing exist.
6. Implement MCP after service interfaces and authorization policy are stable; MCP must not contain duplicate business logic.
7. Use the CLI as an early non-UI integration client for the shared core.
8. Add Desktop and Web clients after API contracts stabilize; Web remains an API client.
9. Treat cross-platform packaging and release signing as platform-specific deliverables, not assumptions inherited from Android.

### 16.3 Approved acceptance criteria

The criteria below are approved design gates. They remain unchecked until code and test evidence satisfy them.

- [ ] Core business logic imports and runs without Flutter, Colab, or a network server.
- [ ] Native supported platforms can start and stop their local backend independently of the UI.
- [ ] Web uses a documented authenticated HTTPS backend endpoint; no browser-hosted FastAPI.
- [ ] MCP and CLI call the same service interfaces as the UI.
- [ ] Google identity credentials are never exposed to MCP tools or ordinary logs.
- [ ] Per-account, per-project, per-task, and per-operation authorization is enforced server-side.
- [ ] Colab stdout/stderr, execution state, and diagnostic events stream with correlation IDs.
- [ ] An external authorized peer can detect a stopped service while that peer and a communication path remain reachable.
- [ ] Incident history and checkpoints survive Colab runtime termination.
- [ ] No VPS is required for the supported local/LAN workflow.
- [ ] NAT, all-peers-offline, Android lifecycle, browser-hosting, and Colab shutdown limits are documented and tested.
- [ ] Mutating repair, destructive actions, and non-idempotent resume are protected by explicit policy/approval.

### 16.4 Explicit non-goals / constraints

- No VPS, always-on relay, or mandatory third-party server.
- No guarantee of global peer-to-peer reachability through arbitrary NAT/firewalls.
- No promise that a stopped Colab runtime can be awakened by its own MCP process.
- No automatic rerun of arbitrary user code after transport loss.
- No account rotation to evade quotas, rate limits, suspension, or enforcement.
- No assumption that all PyPI packages, native wheels, or FastAPI server features work inside Android's embedded Python runtime.
- No silent plaintext credential fallback on any platform.

Review date: 2026-12-29.


## 17. Phase 0 audit status

The initial document-level audit and final plan-level PASS are recorded in [PLAN_AUDIT_REPORT.md](PLAN_AUDIT_REPORT.md), with decisions in [PHASE0_ARCHITECTURE_SECURITY_DECISIONS.md](PHASE0_ARCHITECTURE_SECURITY_DECISIONS.md). PLAN-01..PLAN-05 are complete. The architecture is audit-cleared at the plan level; implementation has not started and remains subject to the per-feature Definition of Done and live configuration/runtime verification.

The review specifically requires:
- explicit in-process versus loopback HTTP communication criteria on Android;
- a complete Web browser session/authentication flow;
- supported no-VPS network topologies and reachability limits;
- an independent peer recovery sequence for stopped Colab runtimes;
- event/checkpoint confidentiality, integrity, retention, and deletion policy;
- trust-boundary diagrams and a capability/authority matrix;
- preservation and validation of existing Google Cloud OAuth clients and signing SHA-1.

No Google Cloud credential or OAuth client recreation is part of this plan. See the Phase 0 decision register for execution trust, supply-chain verification, peer key lifecycle, and browser OAuth transaction requirements.
