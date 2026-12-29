# Feature Roadmap

Status: **Phase 0 audit PASS; Phase 1 security baseline documented; backend API/runtime integration in progress**
Canonical integration baseline: `develop` (task work remains on scoped branches)
Last reviewed: 2026-12-29

This roadmap is the source of truth for feature progress. Work item IDs must remain stable across this file, README Kanban, security documents, tests, and commit messages. Never mark an item Done without implementation evidence and the required verification.

## Status definitions

- **Backlog:** accepted scope, not yet ready to implement.
- **Ready:** dependencies and acceptance criteria are clear; can be started.
- **In Progress:** actively being implemented. Keep this limited to work actually underway.
- **Blocked:** cannot proceed until the listed dependency or decision is resolved.
- **Done:** implementation and its required tests/review are complete. Documentation-only completion does not imply code completion.

## Phase 0 — Architecture and project governance

Planning artifacts PLAN-01..PLAN-05 are complete. The internal adversarial second-pass review closed PLAN-AUD-01..PLAN-AUD-30 at the plan level; Phase 0 is **audit-cleared**. See [PLAN Audit Report](PLAN_AUDIT_REPORT.md) and [Architecture Security Decisions](PHASE0_ARCHITECTURE_SECURITY_DECISIONS.md). No feature implementation has started. Actual OAuth/keystore/runtime/toolchain verification remains mandatory in each implementation Definition of Done.

- [x] **PLAN-01** Define the no-VPS, multi-platform architecture baseline.
- [x] **PLAN-02** Define shared Python core, platform adapters, API, CLI, and MCP boundaries.
- [x] **PLAN-03** Define roadmap IDs, status semantics, and README Kanban convention.
- [x] **PLAN-04** Review and approve architecture acceptance criteria after implementation-level feasibility review; constraints, sequencing, and platform feasibility gates recorded in the architecture blueprint.
- [x] **PLAN-05** Add a lightweight status update checklist so each implementation batch updates README and this roadmap.

## Phase 1 — Security foundation

**Owner review (2026-12-29):** accepted the documented Android local-execution and Colab runtime/Drive exposure assumptions. Free direct P2P is the approved mode: direct connectivity followed by STUN-assisted ICE; TURN/data relay is explicitly disabled. Some NAT/CGNAT combinations may therefore be unreachable. This approval does not claim implementation or universal reachability.

**Current status:** SEC-01 owner review accepted; threat model/test plan and SEC-02..SEC-12 architecture/control contracts are merged to `develop`. Security implementation is partial: OIDC verification and multi-account linking now exist, while platform PKCE/secure-store integration and executable verification remain open.

- [x] **SEC-01** Threat model: assets, trust boundaries, attacker model, abuse cases, and data-flow diagrams. Owner risk review recorded; executable abuse-case verification and implementation controls remain open.
- [ ] **SEC-02** Authentication architecture: Google OAuth per platform, mandatory Authorization Code + PKCE S256 for the browser public-client flow, and no duplicate token persistence. **Partial implementation:** Google OIDC RS256 ID-token verification, issuer/audience/time validation, configured existing OAuth audiences, and injected subject-to-principal resolver are implemented. Platform-specific PKCE/account authorization, live Google verification, and production secure credential-store integration remain open. Backend account-link records store no access/refresh tokens and unlink calls the host credential-removal callback.
- [ ] **SEC-03** Authorization: server-side RBAC/capabilities scoped by account, project, task, and operation. **Partial implementation** — service-level scope/account ownership enforcement, idempotent execution submission, fenced worker claims, and account-scoped runtime/file services are implemented. Prior service tests passed in earlier isolated runs; the new lifecycle/Drive/worker tests have not been executed. Role templates, approvals, AI/MCP allowlists, and policy versioning remain open.
- [ ] **SEC-04** Secret storage adapters for Android Keystore, Windows Credential Manager, macOS Keychain, and Linux Secret Service.
- [ ] **SEC-05** MCP credential lifecycle: separate credentials, scoped permissions, expiry, rotation, and revocation.
- [ ] **SEC-06** Local API hardening: loopback-only defaults, origin/CSRF controls where relevant, request limits, and safe CORS. **Partial** — loopback app factory, Host/Origin, CORS, request-size limits, and security headers implemented; auth middleware, rate limits, and production listener controls remain open.
- [ ] **SEC-07** Remote transport hardening: HTTPS/WSS signaling, peer identity, replay protection, and secure pairing. **Updated for owner decision: free direct P2P only; direct path → STUN-assisted ICE; TURN/relay is disabled and relay results are rejected.** Concrete WebRTC DataChannel transport, signaling/pairing, and live CGNAT tests remain open.

- [ ] **SEC-08** Secret redaction in logs, traces, exceptions, event payloads, and diagnostic bundles. **Partial** — event-journal redactor implemented; other sinks and user-content minimization remain open.
- [ ] **SEC-09** File and execution sandbox policy: path traversal defenses, size limits, working-directory boundaries, and explicit code-execution consent. **Partial** — bounded root-confined local storage and traversal/symlink checks implemented; race-free OS isolation, archive safety, and execution consent remain open.
- [ ] **SEC-10** Audit trail: append-only security events and actor/action/resource attribution. **Partial** — SQLite event journal and cursor replay implemented; tamper resistance, complete audit coverage, and fail-closed mutation gating remain open.
- [ ] **SEC-11** Dependency and supply-chain controls: lockfiles, hashes where practical, vulnerability review, provenance, and enforcement of SHA-19/SHA-26 signing-identity preservation.
- [ ] **SEC-12** Security test suite: auth bypass, cross-account access, token leakage, replay, path traversal, privilege escalation, and unsafe MCP actions.

## Phase 2 — Shared Python backend core

**Current status:** Shared Python core, validated configuration/DI/lifecycle, SQLite repositories, local storage abstraction, versioned API contracts, framework-independence checks, loopback FastAPI host, authenticated domain/file routes, event WebSocket, Google OIDC verifier boundary, Colab runtime inventory/lifecycle provider, Jupyter execution adapter, Drive storage adapter, and backend composition root are implemented on scoped branches. SQLite schema v6/v7/v8/v9 persists complete execution payloads, fenced worker claims, and verified multi-account identity links. Full tests have not yet been executed; live Google account mapping, Colab runtime/Jupyter, Drive acceptance, and platform integration remain open.

- [x] **CORE-01** Create importable backend package and stable service interfaces. Package metadata, immutable contracts, typed errors, service Protocols, editable install, 5 unit tests, and syntax compilation verified in an isolated Python 3.13.5 workspace. Android/Chaquopy compatibility remains open.
- [ ] **CORE-02** Configuration, dependency injection, typed errors, and lifecycle management. **In Progress** — secret-free validated settings, explicit lazy service container with cycle detection, ordered startup/shutdown with rollback, and 9 additional tests pass; editable installation, combined 14-test suite, and compileall pass in an isolated Python 3.13.5 workspace. Static analysis and platform checks remain pending.
- [ ] **CORE-03** SQLite repositories and schema migration framework. **In Progress** — versioned schema v8, parameterized repositories, transaction rollback, foreign-key ownership constraints, durable execution payloads, and atomic fenced worker claims implemented. New migration/worker tests are authored but not executed in this session.
- [ ] **CORE-04** File/storage abstraction for Android, desktop, Colab Local, and Google Drive. **In Progress** — common StorageProvider contract, bounded local filesystem adapter, and Colab Jupyter contents/files adapter with account-scoped service/API are implemented. Buffered reads remain capped at 40 MiB; streamed Range downloads and sequential 8 MiB chunked uploads support files up to 2 GiB. Persistent resumable upload sessions/checkpoints and platform-specific secure roots remain open. New Drive tests are authored but not executed.
- [x] **CORE-05** Versioned Pydantic API contracts and compatibility policy. Strict v1 request models, forward-tolerant response models, generic envelopes, stable error contract, and optional Pydantic API extra; 9 API tests, combined 38-test suite, editable install with `[api]`, and compileall pass in isolated Python 3.13.5 workspace.
- [x] **CORE-06** Unit tests proving core services run without Flutter or FastAPI. Fresh subprocess blocks Flutter/FastAPI/Pydantic imports while exercising settings, SQLite repositories, local file storage, DI, and lifecycle; combined 39-test suite passes in isolated Python 3.13.5 workspace.
- [x] **CORE-07** Platform runtime adapter interface and capability discovery. Explicit RuntimeAdapter Protocol, platform registry, and capability requirement resolver; 8 runtime tests, combined 47-test suite, editable install with `[api]`, and compileall pass in isolated Python 3.13.5 workspace. No concrete Android/Desktop/Colab runtime adapter is claimed implemented.

## Phase 3 — API and platform runtime

- [ ] **API-01** FastAPI REST API under `/api/v1`. **In Progress** — local app factory, health/version routes, authenticated account/project/execution/runtime/runtime-spec/file/streaming endpoints, service-level authorization, safe error envelopes, idempotent execution submission, evidence-backed UNKNOWN reconciliation, interactive stdin, and Google OIDC verifier implementation are present. Live account-principal resolver integration and full API suite execution remain open.
- [x] **API-02** Authenticated WebSocket event stream with reconnect cursors. Durable SQLite event journal, central credential redaction, short-lived single-use connection tickets, scope/account filtering, and cursor-based WebSocket replay; 15 event/ticket/WebSocket tests pass. Google OIDC TokenVerifier is wired through the backend composition root; live OAuth acceptance remains open.
- [ ] **API-03** Health/readiness endpoints and graceful shutdown. **In Progress** — live/ready/version routes and lifecycle integration implemented.
- [ ] **API-04** Local API binds to loopback by default and rejects unauthorized origins/clients. **In Progress** — loopback-only host gate, TrustedHost, exact CORS allowlist, body-size limit, request ID, and security headers implemented.
- [ ] **PLAT-01** Android embedded-Python feasibility spike and supported dependency matrix.
- [ ] **PLAT-02** Android backend lifecycle bridge, foreground execution rules, and Flutter integration.
- [ ] **PLAT-03** Windows backend launcher and credential-store adapter.
- [ ] **PLAT-04** Linux backend launcher and credential-store adapter.
- [ ] **PLAT-05** macOS backend launcher and Keychain adapter.
- [ ] **PLAT-06** Flutter Desktop integration with independently managed backend process.
- [ ] **PLAT-07** Flutter Web API client and secure session handling.
- [ ] **PLAT-08** Cross-platform packaging, upgrade, diagnostics, and uninstall cleanup.

## Phase 4 — Multi-account and Colab runtime management

- [ ] **ACC-01** Unified account registry with per-account state and credential references. **Partial** — migration v8 account-link registry maps one actor to multiple Google subjects, stores metadata only, and enforces one owner per account; per-account health/state and secure-store reference lifecycle remain open.
- [ ] **ACC-02** Primary/backup priority and user-controlled failover policy.
- [ ] **ACC-03** Same-account token refresh before account failover.
- [ ] **ACC-04** Failover only for eligible authentication/availability failures; never bypass quotas, rate limits, suspension, or enforcement.
- [ ] **ACC-05** Account/runtime/project ownership checks and cross-account isolation tests. **Partial** — account link ownership, runtime ownership, project source ownership, and Drive path/account scopes have tests authored; complete suite execution and full cross-account acceptance remain open.
- [ ] **COLAB-01** Extract Colab API and Jupyter execution logic into backend adapters. **Partial** — GoogleColabRuntimeProvider and JupyterKernelClient/ColabExecutionAdapter are implemented; live runtime acceptance remains open.
- [ ] **COLAB-02** Runtime lifecycle operations with explicit account ownership. **Partial** — list/get/create/delete provider and authorized REST/service layer implemented; live lifecycle verification remains open.
- [ ] **COLAB-03** Jupyter execution, stdin, cancellation, and output streaming through shared services. **Partial** — `.py`/`.ipynb` execution, stdin/output callbacks, Jupyter interrupt, atomic queued cancellation, running cancellation, and startup orphan-to-UNKNOWN reconciliation implemented; bounded event-journal output and authenticated stdin are implemented; full output backpressure/chunking, multi-process worker leases and live runtime tests remain open.
- [ ] **COLAB-04** Drive mount and file operations with bounded streaming and resumable transfers. **Partial** — account-scoped `/content` list/read/write/mkdir/delete service/API, HTTP Range downloads, and chunked uploads up to 2 GiB implemented; Drive mount orchestration, persistent resumable upload sessions, transfer checkpoints, and live large-file acceptance remain open.
- [ ] **COLAB-05** Colab runtime capability and environment discovery. **Partial** — concrete runtime inventory and lifecycle adapter implemented; accelerator/capability discovery and live acceptance remain open.

## Phase 5 — Real-time observability and Colab AI debugging

- [ ] **OBS-01** Structured event envelope and correlation IDs across account/project/task/runtime. **Partial** — durable worker lifecycle events include account and execution trace correlation; full API/runtime/Drive correlation remains open.
- [ ] **OBS-02** Structured logs, redaction, bounded buffering, and persistent event journal. **Partial** — SQLite event journal and credential redactor exist; worker lifecycle events are integrated, but all adapter logs and buffering policies remain open.
- [ ] **OBS-03** Live stdout/stderr/progress/kernel event stream from Colab. **Partial** — Jupyter output is persisted as bounded execution.output events; authenticated stdin prompts/replies are wired through the event WebSocket. Full backpressure, UI acceptance, and live runtime tests remain open.
- [ ] **OBS-04** Trace spans and timing for API, runtime, execution, and recovery operations.
- [ ] **OBS-05** Resource telemetry: RAM, disk, GPU/VRAM when available, and process state.
- [ ] **DBG-01** Colab preflight checker for Python, pip, dependencies, imports, filesystem, and hardware capabilities.
- [ ] **DBG-02** Error classifier for missing packages, import/version conflicts, CUDA, OOM, disk, permission, network, kernel, and build failures.
- [ ] **DBG-03** Diagnostic bundle with relevant logs, environment facts, package metadata, and source revision.
- [ ] **DBG-04** AI diagnosis interface that treats logs/repository content as untrusted evidence, not instructions.
- [ ] **DBG-05** Repair planner that proposes minimal, explainable changes with risk classification.
- [ ] **DBG-06** Policy-gated repair executor and post-repair verification.
- [ ] **DBG-07** Safe retry/resume rules using idempotency and task checkpoints.
- [ ] **DBG-08** Tests using simulated Colab failures and representative dependency/CUDA/environment errors.

## Phase 6 — Watchdog, incident management, and recovery

- [ ] **WD-01** Independent heartbeat and health probes for backend, MCP, worker, and database.
- [ ] **WD-02** Peer registry and secure pairing between user-controlled devices.
- [ ] **WD-03** Failure detection with retry windows to distinguish transient network loss from process death.
- [ ] **WD-04** Incident journal persisted outside Colab and replayed after reconnect.
- [ ] **WD-05** Recovery orchestration initiated by a surviving authorized peer.
- [ ] **WD-06** Colab reconnect and MCP bootstrap after runtime recovery.
- [ ] **WD-07** Checkpoint format and user-approved resume workflow.
- [ ] **WD-08** Offline/all-peers-down behavior and NAT/reachability limitations documented and tested.

## Phase 7 — MCP Server and AI client integration

- [ ] **MCP-01** App-specific MCP adapter using the official Python MCP SDK, hosted only on an explicitly supported app platform (Android/Desktop/CLI).
- [ ] **MCP-02** Authenticated client integration with Google's managed Colab MCP endpoint `https://colaboratory.googleapis.com/mcp`; no custom server deployment inside a Colab runtime.
- [ ] **MCP-03** Separate app MCP credentials, rotation/revocation, and tool-level authorization; Google OAuth remains separate.
- [ ] **MCP-04** Read-only monitoring tools for account/runtime/task/log/incident state.
- [ ] **MCP-05** Execution, file, recovery, and repair tools with per-tool permission policies and exact-action approval.
- [ ] **MCP-06** App adapter lifecycle and secure refresh of short-lived Colab runtime connection information.
- [ ] **MCP-07** End-to-end integration tests against Google's official endpoint and a supported MCP client.
- [ ] **MCP-08** Recovery behavior while Colab runtimes are stopped; Google-managed MCP endpoint remains available to list/create/reuse runtimes, subject to user auth and quota.

## Phase 8 — User CLI

- [ ] **CLI-01** Python CLI package and `gcm` command entry point.
- [ ] **CLI-02** Browser/device Google authorization and secure credential helper integration.
- [ ] **CLI-03** Account, runtime, project, file, and execution commands.
- [ ] **CLI-04** Live logs, diagnostics, incidents, and recovery commands.
- [ ] **CLI-05** MCP server lifecycle and token management commands.
- [ ] **CLI-06** JSON output, shell completion, and non-interactive scripting mode.
- [ ] **CLI-07** CLI unit, integration, and security tests.

## Phase 9 — Quality, documentation, and release

- [ ] **QA-01** Cross-platform unit and integration test matrix.
- [ ] **QA-02** Security review against OWASP ASVS/API Security guidance and project SHA checklist.
- [ ] **QA-03** Performance, long-running task, reconnect, and resource-leak tests.
- [ ] **QA-04** Backup/restore and schema migration verification.
- [ ] **QA-05** User documentation, architecture diagrams, threat model, and operations guide.
- [ ] **QA-06** Release packaging and signed artifacts for supported platforms.
- [ ] **QA-07** Final acceptance audit and release readiness review.

## Implementation order and dependency notes

1. Finish threat model and security contracts before exposing new APIs or MCP tools.
2. Build the Python core and tests before moving business logic out of Flutter.
3. Prove Android Python runtime compatibility early; do not assume all desktop packages work on Android.
4. Add observability contracts before Colab debugger and AI repair features.
5. Add independent watchdog and durable event journal before claiming server-crash awareness.
6. Implement MCP as an adapter after service interfaces and authorization are stable.
7. Build CLI early enough to exercise backend without any UI.
8. Add Web/Desktop clients after API contracts stabilize.

## Definition of Done

A work item may be checked only when:
- implementation exists on this branch;
- tests or explicit verification evidence are recorded;
- security implications are reviewed for sensitive paths;
- README Kanban and this roadmap agree;
- commit SHA and verification notes are recorded in the relevant progress log.

## Batch status update checklist (PLAN-05)

Use this checklist at the end of every coding, documentation, or audit batch. The repository is the source of truth; do not rely on chat history as the only progress record.

- [ ] Confirm the task branch was created from the latest `develop` HEAD; inspect both refs before editing.
- [ ] Restate the exact stable work-item IDs being changed; do not silently expand scope.
- [ ] Check dependencies and acceptance criteria; mark blocked items with the blocking reason.
- [ ] Implement the complete batch and add/update focused tests or review evidence.
- [ ] Run the relevant automated checks; record commands, pass/fail, and any checks not run.
- [ ] Review security implications, secret exposure, account/resource boundaries, and destructive side effects.
- [ ] Update each work item's status here; Done requires implementation plus required verification, not documentation alone.
- [ ] Update the README Kanban so its columns and current execution pointer match this roadmap.
- [ ] Append a dated progress-log row with work-item IDs, summary, evidence/tests, limitations, and commit SHA.
- [ ] Verify the final commit exists on this branch and that README/roadmap agree after the write.
- [ ] In the user-facing report, distinguish implemented, tested, unverified, and blocked work. Never imply a test or device check ran if it did not.

## Progress log

| 2026-12-29 | OBS-01/02/03, CORE-03 | Added durable spans, metrics, execution checkpoints, account-scoped telemetry ingestion/query APIs, and worker-generated claim/terminal checkpoints plus execution duration spans/histograms. Tests authored but not executed. | `ee1c512960070ce354bf23f3ffcc818ff4141530` |
| 2026-12-29 | CORE-04, COLAB-04, API-01 | Added streamed file download via HTTP Range, sequential 8 MiB Colab contents upload chunks with final -1 marker, 8 MiB disk-spooled API uploads, and 2 GiB transfer caps. Persistent resumable upload sessions/checkpoints remain open. Tests authored but not executed. | `f4d4a9eb801f35f25a886d794191741bdd77553a` |
| 2026-12-29 | CORE-03, API-01, OBS-01 | Added evidence-backed UNKNOWN reconciliation with atomic terminal transition and SQLite audit record (actor/outcome/evidence/time). Reconciliation never requeues or replays code. Tests authored but not executed. | `108a13e0466d0ee1bf981beb3e0a3dd4dcb958c1` |
| 2026-12-29 | COLAB-03, OBS-03, API-01 | Added bounded Colab output events, authenticated WebSocket stdin replies, 64 KiB stdin input limit, 1,800-character output chunks, and 16 KiB event payload bound, prompt expiry, and cancellation wake-up for pending input. Input values are not journaled. Tests authored but not executed. | `d774ad0fe8a70ffc9fe251062b2b0ad5aa60bf4a` |
| 2026-12-29 | COLAB-02/05, API-01 | Added GET runtime-spec discovery with per-account eligibility, enforced eligible specs before runtime creation, UUIDv4 requestId validation, runtime state inference from connectionInfo, and explicit RESOURCE_EXHAUSTED/FAILED_PRECONDITION mapping. OAuth scope requirement documented. Tests authored but not executed. | `95a921cb278ea44d7245be54888207867346f5e4` |
| 2026-12-29 | CORE-03, COLAB-03, OBS-01 | Added atomic queued/running cancellation, Jupyter kernel interrupt, CANCELLED fencing, startup reconciliation of orphaned RUNNING/CANCELLING claims to UNKNOWN, and worker cancellation events. Single-process SQLite worker assumption documented; tests authored but not executed. | `fe6f8441e740f181da7933d64111152cae957f32` |
| 2026-12-29 | ACC-01/05, SEC-02, API-01 | Added migration v8 account-link registry, independently verified secondary Google ID-token linking, database-backed principal resolution, and host secure-store removal callback on unlink. Tokens are not persisted. New tests authored but not executed. | `5927a21a416fd4d7c2f155a9c918b1e12fe68a11` |
| 2026-12-29 | SEC-02/03, CORE-03/04, API-01, COLAB-01..05, OBS-01 partial | Added Google OIDC verifier/factory, Colab v1beta runtime inventory/lifecycle provider, Jupyter `.py`/`.ipynb` executor, scoped Drive file service/API, complete backend composition root, and lifecycle-managed fenced worker with event-journal checkpoints. Tests authored but not executed; live Google/Colab/Drive verification remains open. | `3c56d5712bd00b1a2b492cbe1c9a00d512c6e238` |
| 2026-12-29 | COLAB-05 / API-01 | Added SQLite v5 account-owned runtime inventory, provider interface, authorization-enforcing runtime service, and authenticated REST list/detail routes. Added runtime service and API isolation tests; automated execution is pending because this GitHub-only editing session has no repository test runner. Concrete Google Colab provider, live OAuth, and runtime lifecycle operations remain open. | `feature/backend-core-completion` |
| 2026-12-29 | CORE-03 / SEC-03 / COLAB-03 partial | Added SQLite migrations v6/v7 to persist source URI/mode and fence atomic worker claims. Added single-attempt worker orchestration: proven failures become failed, ambiguous failures become unknown, and no automatic replay occurs. Added repository and worker tests plus queue semantics documentation. Tests not executed in this GitHub-only session; Colab execution transport and reconciliation remain open. | `5a58ed694283997a5c15c9cbafb29ff4909a4c5c` |


| 2026-12-29 | SEC-07 managed relay | Added Cloudflare Realtime TURN credential adapter using the official generate-ice-servers endpoint, short-lived credentials, response validation, and mandatory TURN/TLS-443. 10 provider tests and combined 112-test suite pass; editable `[api,test]` install and compileall pass in isolated Python 3.13.5 workspace. Secret-store adapter and real WebRTC/CGNAT transport remain open. | `feature/cloudflare-turn-provider` |

| 2026-12-29 | SEC-07 partial | Added pluggable peer connectivity coordinator: direct first, then ICE with validated ephemeral relay credentials, then explicit TURN-over-TLS port 443 fallback. Rejects unverified peer identity or unencrypted paths; relay secrets hidden from repr. 9 connectivity tests and combined 98-test suite pass in isolated Python 3.13.5 workspace. Real managed relay/provider and carrier CGNAT tests remain open. | `feature/peer-connectivity-fallback` |

| 2026-12-29 | API-01 domain routes | Added authenticated account/project/execution endpoints that delegate to service-level SEC-03 authorization, plus safe error envelopes and idempotent execution submission/cancellation. 10 API domain tests and combined 89-test suite pass; editable `[api,test]` install and compileall pass in isolated Python 3.13.5 workspace. Real OAuth verifier and runtime execution remain open. | `feature/api-domain-routes` |

| 2026-12-29 | SEC-03 partial | Added deny-by-default scope/account policy, authorized account/project/execution services, and schema migrations for idempotency key plus request fingerprint. 9 service tests and combined 79-test suite pass; editable `[api,test]` install and compileall pass in isolated Python 3.13.5 workspace. | `feature/core-authorized-services` |

| 2026-12-29 | SEC-03 partial | Added service-level scope/account authorization for account, project, and execution services; added durable idempotency keys and request fingerprints to execution records. Tests cover cross-account denial, scope enforcement, duplicate retries, altered-payload conflicts, and cancellation state. | `feature/core-authorized-services` |

| 2026-12-29 | API-02 | Added SQLite event journal migration v2, credential redaction, account-filtered cursors, short-lived single-use WebSocket tickets, Bearer-verifier contract, and reconnectable event stream. 7 event-journal/ticket tests plus 8 WebSocket tests; combined 70-test suite passes in isolated Python 3.13.5 workspace. Editable `[api,test]` install and compileall pass. | `feature/api-event-stream` |

| 2026-12-29 | API-01/API-03/API-04 | Added FastAPI v1 local app factory with health/readiness/version routes, lifecycle integration, loopback-only host gate, exact CORS allowlist, TrustedHost, bounded request bodies, request IDs, and security headers. 8 API host tests and combined 55-test suite pass in isolated Python 3.13.5 workspace; editable `[api,test]` install and compileall pass. Domain routes/auth/WebSocket remain open. | `feature/api-host-foundation` |

| 2026-12-29 | CORE-06 | Fresh-process import guard blocks Flutter/FastAPI/Pydantic while exercising settings, SQLite repositories, local storage, DI, and lifecycle. Combined 39-test suite, editable `[api]` install, and compileall pass in isolated Python 3.13.5 workspace. | `feature/core-isolation-tests` |

| 2026-12-29 | CORE-06 | Added fresh-process isolation test with import guard for Flutter/FastAPI/Pydantic; exercised settings, SQLite account/project repositories, local file storage, DI, and lifecycle in a clean interpreter. Combined 39 tests, editable `[api]` install, and compileall pass in isolated Python 3.13.5 workspace. | `feature/core-isolation-tests` |

| 2026-12-29 | CORE-05 | Added optional Pydantic API dependency extra and versioned v1 contracts for accounts, projects, runtimes, execution, pagination, generic responses, and safe errors. Request models reject unknown fields; response models tolerate additive fields. Verification pending. | `feature/core-api-contracts` |

| 2026-12-29 | CORE-03 | Added stdlib SQLite connection/transaction lifecycle, versioned schema migrations, account/project/execution repositories, no-credential-column checks, and account/project composite ownership integrity. 9 storage tests and 23 combined CORE tests pass in isolated Python 3.13.5 workspace; editable install and compileall pass. | `feature/core-sqlite-repositories` |

| 2026-12-29 | CORE-02 | Added validated secret-free settings with disabled loopback API defaults, explicit DI container with singleton caching/cycle detection, and ordered lifecycle startup/shutdown with rollback. 9 additional unit tests, combined 14-test suite, editable install, and compileall pass in isolated Python 3.13.5 workspace; static analysis and embedded-runtime compatibility remain open. | `feature/core-config-lifecycle` |

| 2026-12-29 | CORE-01 | Added Python package metadata, platform-neutral immutable contracts, typed backend errors, service Protocols, and initial unittest coverage. Editable installation succeeded and 5 unit tests passed in an isolated Python 3.13.5 workspace using the exact branch source contents. Static analysis and embedded-Python compatibility remain unverified. | `feature/core-python-package` |

| 2026-12-29 | PHASE1-SECURITY-BASELINE | Consolidated SEC-02 authentication architecture and SEC-03..SEC-12 control contracts onto a fresh branch from current develop; owner-approved SEC-01 risk review and NAT/CGNAT traversal requirement carried forward. Documentation only. | Pending PR |

| 2026-12-29 | SEC-01 | Added threat-model draft and 18 mapped abuse-case test scenarios (ST-01..ST-18). Owner review and executable security tests remain open. | `995adb7`, `903703f` |


| 2026-12-29 | BASELINE-METADATA | Reconciled remaining architecture blueprint and security register headers: historical authoring branch retained as provenance; `develop` identified as canonical integration baseline. Documentation-only. | `123d865`, `9941063` |


| 2026-12-29 | BASELINE-DOCS | Reconciled roadmap branch metadata and batch checklist; clarified historical audit execution branch versus canonical `develop`; corrected branching-strategy migration wording. Documentation-only; no feature code or runtime tests changed. | `d15c98e`, `61d35d0`, `6d5a805` |


| 2026-12-29 | SEC-07 | Owner decision implemented in policy layer: direct P2P first, STUN-assisted ICE second, TURN/data relay disabled; relay results rejected; README and SEC-07 documentation synchronized. 8 policy tests added; execution and real network verification pending. | `feature/p2p-only-connectivity` / PR #23 |

| Date | Work item(s) | Change / evidence | Commit |
|---|---|---|---|
| 2026-12-29 | PLAN-01..PLAN-03 | Architecture blueprint, feature roadmap, SHA audit register, and five-column README Kanban published; planning only, no new feature code | `654cf29`, `4fd38b0`, `e0bb1f8`, `c4a07f9` |
| 2026-12-29 | PLAN-04 | Approved implementation-level feasibility review, platform constraints, sequencing, and design acceptance gates; no implementation claim | `cd230ba2bd28805b4500d4d9ff9cf8c1e3a29eb1` |
| 2026-12-29 | PLAN-05 | Added batch status checklist; synchronized README Kanban and current execution pointer | `dcf1fe67fc019d9360ee074e14b6ac396e144d1c`, `07ab3e63b62a1aad512120808e846417e2e604fd` |


## Phase 0 audit gate

- [x] Independently verify remediation for PLAN-AUD-01 — Android in-process versus loopback API decision.
- [x] Independently verify remediation for PLAN-AUD-02 — Web authentication/session and browser security flow.
- [x] Independently verify remediation for PLAN-AUD-03 — Supported no-VPS peer network topologies and limitations.
- [x] Independently verify remediation for PLAN-AUD-04 — Independent peer recovery sequence and credential authority.
- [x] Independently verify remediation for PLAN-AUD-05 — Observability/checkpoint data lifecycle and integrity policy.
- [x] Independently verify remediation for PLAN-AUD-06 — Trust-boundary and credential/data-flow diagrams.
- [x] Independently verify remediation for PLAN-AUD-07 — Remove or clearly deprecate stale wrapper workflow documentation.
- [x] Independently verify remediation for PLAN-AUD-08 — Freeze existing Google Cloud OAuth clients and signing SHA-1 as compatibility constraints.
- [x] Independently verify remediation for PLAN-AUD-09 — Decide repository branch/commit integrity policy.
- [x] Independently verify remediation for PLAN-AUD-10 — Define actor/resource/operation capability and approval matrix.
- [x] Independently review PLAN-AUD-11 — Local Android and Colab execution trust boundary; sandbox claims and user consent.
- [x] Independently review PLAN-AUD-12 — Colab runtime credential and mounted Drive exposure to notebook code.
- [x] Independently review PLAN-AUD-13 — Mandatory authenticated encryption and peer identity/key lifecycle.
- [x] Independently review PLAN-AUD-14 — Immutable recovery source, dependency lock, and artifact provenance verification.
- [x] Independently review PLAN-AUD-15 — Retire the legacy main.py / colab_manager.py wrapper workflow consistently.
- [x] Independently review PLAN-AUD-16 — Canonical separation of SEC roadmap IDs and SHA control-register IDs.
- [x] Independently review PLAN-AUD-17 — Complete browser OAuth transaction, callback, and session binding.
- [x] Independently review PLAN-AUD-18 — Phase 0 scope and distinction between existing Android baseline and new multi-platform plan.
- [x] Independently review PLAN-AUD-19 — Enforce the existing canonical debug keystore path and fixed registered signing SHA-1; no auto-generation.
- [x] Independently review PLAN-AUD-20 — Default-deny external AI diagnostic data disclosure, consent, and retention policy.
- [x] Independently review PLAN-AUD-21 — Privileged backend egress allowlists and SSRF defenses.
- [x] Independently review PLAN-AUD-22 — Exact-action approval binding, expiry, and replay resistance.
- [x] Independently review PLAN-AUD-23 — SQLite, project-file, temporary-data, and export protection at rest.
- [x] Independently review PLAN-AUD-24 — Distinct local logout, unlink, and provider-side OAuth revocation semantics.
- [x] Independently review PLAN-AUD-25 — Durable task state machine and request-level idempotency.
- [x] Independently review PLAN-AUD-26 — Web CSP, security headers, and safe rendering of untrusted output.
- [x] Independently verify PLAN-AUD-27 — Debug and release APK signer checks run before artifact publication and enforce the fixed existing signing fingerprint.
- [x] Independently review PLAN-AUD-28 — Cryptographically verify Flutter, Android SDK, Gradle, and wrapper toolchain artifacts before execution.
- [x] Independently review PLAN-AUD-29 — Use Google's managed Colab MCP endpoint with existing OAuth, no runtime-hosted listener or tunnel.
- [x] Independently review PLAN-AUD-30 — Prevent direct AI clients from bypassing app authorization and approval for privileged Colab tools.
- [x] Complete internal adversarial second-pass review; all 30 findings closed at plan level (2026-12-29).

The Phase 0 design gate is closed. Feature implementation is proceeding on scoped branches; each feature still must satisfy its implementation, security, and verification Definition of Done before it can be marked Done.

| Date | Work item(s) | Change / evidence | Commit |
|---|---|---|---|
| 2026-12-29 | PLAN-AUD-01..PLAN-AUD-10 | Initial document audit; 6 High and 4 Medium findings recorded in PLAN_AUDIT_REPORT.md. No feature code changed; gate closed pending remediation. | See audit-report commit |


| 2026-12-29 | PLAN-AUD-01..PLAN-AUD-30 | Internal adversarial second-pass plan review PASS; all 30 design findings closed. Google-managed Colab MCP endpoint selected; signing/toolchain guards hardened; legacy wrappers retired. No feature implementation started. Runtime/Console/build verification remains per-feature DoD. | `5e7ebff24068b2c35b743f669c2a01fabf27993c` plus final audit-synchronization commits; see branch history |
