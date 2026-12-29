# Architecture Blueprint

Status: **Design baseline — implementation not started**
Branch: `mcp-server-colab`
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

FastAPI is the API host, Pydantic defines contracts, SQLAlchemy/SQLite provides local persistence, and asyncio coordinates asynchronous work. Keep core services callable without starting FastAPI so Android, CLI, MCP, and tests can reuse them.

## 5. Platform runtime model

| Platform | Backend execution model | Important constraint |
|---|---|---|
| Android | Embedded Python runtime integrated with Flutter | Android process/background lifecycle; bind local API to loopback only |
| Windows | Native Python process | Use OS credential store and process supervisor |
| Linux | Native Python process | Use Secret Service when available; never store plaintext secrets |
| macOS | Native Python process | Use Keychain |
| Desktop Flutter | Flutter UI plus local Python sidecar | UI and backend have independent lifecycle |
| CLI | Native Python package and command process | Browser/device authorization; secure credential helper |
| Web | Browser UI calling a backend host | Browser is not a native FastAPI runtime |
| Colab | Python worker and optional MCP process | Both disappear when the Colab runtime stops |

Android implementation must validate the selected embedded Python runtime and package compatibility. Chaquopy is the current candidate, not an assumption that every Python wheel or server feature works on Android.

## 6. API and communication contracts

- REST API: versioned under `/api/v1`.
- Live events: authenticated WebSocket stream with reconnect cursors.
- Event envelope: `event_id`, `timestamp`, `source_id`, `account_id`, `project_id`, `task_id`, `trace_id`, `severity`, `event_type`, and redacted `payload`.
- MCP: adapter calls the same backend service interfaces; no duplicate Colab business logic.
- Peer monitoring: authenticated, mutually identified peers; no implicit trust based on LAN membership.
- Remote transport: HTTPS/WSS only. Local API defaults to loopback. No public bind by default.

## 7. Multi-account model

- Each Google account has a stable internal account ID and separately managed authorization state.
- Google access tokens remain in supported platform credential/identity facilities; never store them in ordinary SQLite rows, preferences, logs, or MCP configuration.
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

Logs are untrusted data. Text found in output, notebooks, repositories, or exception messages must never be treated as instructions to the AI agent.

## 9. Observability and external watchdog

- Every process exposes a local health/readiness check.
- Independent peers probe reachable endpoints and record heartbeat gaps.
- The event journal is persisted outside the Colab runtime so a Colab crash does not erase already received diagnostics.
- On reconnect, clients fetch events after the last acknowledged cursor.
- A watchdog cannot report a failure to an AI client if every device and communication path is offline. This is a physical availability limit, not a software bug.
- Without a VPS, remote peer-to-peer reachability across NAT/firewalls is not guaranteed. Initial support should cover local/LAN and explicitly configured reachable endpoints; do not claim universal internet reachability.

## 10. MCP boundary

The MCP server is a thin, authenticated adapter over backend service interfaces. It uses a dedicated MCP credential, separate from Google OAuth and local backend sessions. Tools are scoped by account, project, and operation class.

Read-only tools can be enabled separately from mutation tools. High-impact operations require explicit user approval. MCP hosted only in Colab is unavailable while that runtime is stopped; an independent Android/Desktop/CLI control plane must restore the runtime and bootstrap MCP.

## 11. Persistence and recovery

- SQLite stores local metadata, task state, event cursors, and audit references.
- JSONL event journal supports append-only diagnostics and export.
- Google Drive is an optional user-controlled persistence target for project data and selected checkpoints, not a backend host or always-on monitor.
- Checkpoints include task identity, source revision/hash, inputs reference, last confirmed stage, and side-effect status.
- Secrets and live proxy credentials are excluded from checkpoints.
- A recovered runtime is a new execution environment; in-memory kernel state and temporary `/content` files are not presumed recoverable.

## 12. Proposed repository layout

```text
backend/                 Shared Python business logic and API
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

## 13. Architecture acceptance criteria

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
