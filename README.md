# Google Colab Manager

Standalone Android application for managing Google Colab accounts, runtimes, Google Drive workflows, and remote tasks.

> **Development status:** The shared Python backend now has a composition root, loopback FastAPI host, Google OIDC verifier and verified multi-account linking, Colab runtime inventory/lifecycle provider, Jupyter script/notebook executor, account-scoped Drive file service, durable queue/worker loop, Jupyter interrupt cancellation, conservative crash-to-UNKNOWN recovery, and event-journal lifecycle signals. Backend completion is still gated on executing the new suite and live Google/Colab/Drive integration verification. MCP, CLI, and frontend work remain paused.

## Project Kanban — `develop`

> Board ini adalah ringkasan status resmi. Detail, acceptance criteria, dan riwayat pekerjaan ada di `docs/FEATURE_ROADMAP.md`. Jangan mengubah status menjadi Done tanpa kode dan bukti verifikasi.

### Done
- [x] **BASE-01** Existing Flutter Android foundation, Google account integration, SQLite, Projects workspace, and Colab/Jupyter execution baseline.
- [x] **BASE-02** Multi-account runtime listing and account-scoped Colab API foundation.
- [x] **REC-01** Guarded Colab session recovery foundation; replacement compute requires explicit opt-in.
- [x] **PLAN-01–PLAN-03** Architecture blueprint, roadmap, stable work-item IDs, SHA audit register, and Kanban governance documented.
- [x] **PLAN-04** Implementation-level architecture feasibility review approved; platform constraints, dependency gates, and acceptance criteria documented.
- [x] **PLAN-05** Batch status checklist added to the roadmap to keep implementation, tests, Kanban, progress log, and commit evidence synchronized.
- [x] **PLAN-AUD-01..PLAN-AUD-30** Phase 0 plan-level architecture/security audit passed; all 30 design findings closed.
- [x] **AUDIT-HARDENING** Retired legacy Colab wrappers, enforced existing Android signing identity for debug/release APKs, and pinned/verified build-toolchain archives; no application features added.
- [x] **CORE-01** Shared Python package skeleton, typed errors, immutable contracts, and service protocols merged to `develop`; isolated install and 5 tests passed.
- [x] **CORE-05** Versioned Pydantic v1 API contracts and compatibility policy; optional API dependency extra, 9 API tests, and combined 38-test suite passed in isolated Python 3.13.5 workspace.
- [x] **CORE-06** Fresh-process isolation test proves shared core operations run without importing Flutter, FastAPI, or Pydantic; combined 39-test suite passed.
- [x] **CORE-07** Explicit platform runtime adapter Protocol, registry, and capability resolver; 8 tests passed. Concrete platform adapters remain PLAT work.
- [x] **API-02** Authenticated reconnectable WebSocket event stream with one-time tickets, account filtering, cursor replay, and redacted SQLite event journal; 15 event/ticket/WebSocket tests passed.

### In Progress
- **API-01** Authenticated account/project/execution, runtime inventory/lifecycle, and runtime file list/read/write/delete routes are implemented. Google OIDC ID-token verification and verified secondary-account linking are implemented with configured existing OAuth audiences, database-backed account links, an injected subject-to-principal/scope resolver, and a platform credential-removal callback. New API tests are authored but not executed in this session.
- **API-03 / API-04** Local FastAPI health/readiness, lifecycle, loopback-only binding, exact CORS allowlist, request-size limits, request IDs, and security headers implemented; remote TLS and rate limits remain open.
- **CORE-02** Secret-free validated settings, explicit DI container, and ordered lifecycle manager merged to `develop`; 9 tests pass. Static analysis and Python 3.10/Chaquopy compatibility remain open.
- **CORE-03** Versioned SQLite schema v10 persists complete execution payloads, atomic worker claim nonces, and multi-account identity links. Queue/worker tests are authored but not executed in this session.
- **COLAB-01–COLAB-05 (partial)** Google Colab v1beta inventory/create/get/delete provider, ephemeral runtime proxy credentials, Jupyter `.py`/`.ipynb` executor, account-scoped `/content` Drive file API, and capability-ready runtime summaries are implemented. Live runtime/cancellation acceptance, full output backpressure/chunking and UI acceptance, resumable transfers, manual UNKNOWN reconciliation, and accelerator capability probing remain open.
- **CORE-04** Shared StorageProvider contract and bounded root-confined local adapter merged to `develop`; 6 file tests pass; combined 29-test suite, editable install, and compileall pass. Google Drive and platform-native providers remain open.
- **SEC-02 / SEC-03 (partial)** Google OIDC RS256 verification, configured OAuth audiences, injected principal resolution, deny-by-default scopes/account ownership, idempotent requests, and fenced worker claims are implemented. Platform PKCE/account authorization flows, production scope policy, role/approval policy, and executable security audit remain open. The backend never stores Google access/refresh tokens; the host supplies secure-store read/remove callbacks.
- **SEC-07** Free direct P2P policy: direct path first, STUN-assisted ICE second, and no TURN/relay fallback. Policy tests cover rejection of relay paths; concrete WebRTC transport, signaling/pairing, and live CGNAT verification remain open.

- **SEC-01** Threat model and 18-case security test plan owner-reviewed. Android local execution and Colab runtime/Drive exposure accepted as explicit risks; direct P2P and STUN-assisted ICE are the approved free connectivity mode; TURN/data relay is not permitted. Implementation and executable verification remain open.
- **SEC-02** Cross-platform authentication architecture and 15 negative-test scenarios documented; OAuth implementation and live verification remain open.

### Ready
- **SEC-03–SEC-12** Security control contracts documented; implementation and executable verification remain open.

### Backlog
- **Backend verification gate** Full test execution, live Google OAuth/account-principal mapping, Colab runtime lifecycle/Jupyter execution, Drive file acceptance, live cancellation/recovery acceptance, manual UNKNOWN reconciliation, and platform-specific embedded-Python checks remain outstanding.
- [ ] **API-01–API-04 remaining** Live OAuth/principal resolver integration, production rate limits, and any separately approved remote TLS/peer transport; loopback host, OIDC verifier, REST/file contracts, health routes, and event WebSocket foundations are implemented.
- [ ] **ACC-01 partial / ACC-05 partial:** Verified Google account linking, one-owner-per-account isolation, database-backed principal resolution, and secure-store cleanup callback are implemented; per-account health/state and full cross-account suite execution remain open. **ACC-02–ACC-04** priority/failover policy remains backlog and must never bypass quota or enforcement.
- [ ] **COLAB-01–COLAB-05 remaining** Live acceptance, full output backpressure/chunking and UI acceptance, persistent resumable upload sessions/transfer checkpoints, runtime capability probing, and manual UNKNOWN reconciliation.
- [ ] **OBS-01–OBS-05 remaining** Worker lifecycle events and durable event journal exist; complete cross-platform structured logs, live output streaming, trace spans, metrics, and resource telemetry remain open.
- [ ] **DBG-01–DBG-08** Colab preflight, error diagnosis, repair, and verification.
- [ ] **WD-01–WD-08** Independent watchdog, peer monitoring, incident journal, and recovery.
- [ ] **MCP-01–MCP-08** Google-managed Colab MCP integration and app-specific policy adapter.
- [ ] **CLI-01–CLI-07** Standalone user CLI.
- [ ] **PLAT-01–PLAT-08** Android, Windows, Linux, macOS, Desktop, and Web runtime adapters.
- [ ] **QA-01–QA-07** Cross-platform quality, security audit, and release.

### Blocked / Constraint
- [ ] **WD-08 / MCP-08** Peer connectivity uses direct IPv6/P2P plus STUN-assisted ICE only in free mode. Some CGNAT/symmetric-NAT/firewall combinations cannot be traversed without a relay; report an explicit unavailable state rather than silently routing data through a relay.

### Current execution pointer
- **Current phase:** Phase 3 — API and platform runtime integration.
- **Next item:** Execute the complete backend test suite, fix every failure, then perform live OAuth, Colab runtime/Jupyter, and Drive acceptance plus crash/cancellation/reconciliation tests.
- **Active work:** `feature/backend-core-completion` (backend composition, OIDC, Colab lifecycle/Jupyter, Drive API, execution worker, and observability checkpoints).
- **Last progress update:** 2026-12-29.
- **Progress rule:** At the end of every implementation batch, update this board and the roadmap progress log with the commit SHA, tests, and verification result.

Branch workflow: [Branching Strategy](docs/BRANCHING_STRATEGY.md). All new work starts on a task-specific branch from `develop`; reviewed PRs integrate into `develop`, and only audited releases move from `develop` to `main`.

See also: [Architecture Blueprint](docs/ARCHITECTURE_BLUEPRINT.md) · [Feature Roadmap](docs/FEATURE_ROADMAP.md) · [Security SHA Register](docs/SECURITY_SHA_REGISTER.md) · [Phase 0 Plan Audit](docs/PLAN_AUDIT_REPORT.md) · [Architecture Security Decisions](docs/PHASE0_ARCHITECTURE_SECURITY_DECISIONS.md).

## Features in this branch

- Flutter Material 3 interface with system/light/dark themes.
- Local SQLite storage for account metadata and task history.
- Google Sign-In for adding accounts, plus Android Google Identity AuthorizationClient for silent per-saved-account Colab authorization and token renewal.
- On app launch, the app checks every saved account by its stored Google email using an account-specific authorization request. It does not invoke the Google account chooser or require a sign-in action just to refresh sessions.
- Session listing and runtime operations use the matching saved account. OAuth access tokens are managed by Google Play services and are never stored in SQLite, preferences, or logs.
- Official Colab v1beta API client for listing runtimes, listing eligible runtime specs, creating runtimes (including long-running operation polling), retrieving runtimes, and deleting runtimes.
- Project-based Python (.py) and Jupyter Notebook (.ipynb) execution locally on Android or remotely on Colab, with persistent remote task history and streamed Colab output.
- Interactive Jupyter stdin prompts for scripts and Drive authorization.
- Idempotent Google Drive mount check on the selected runtime, configurable auto-mount before tasks, and a remote file browser for listing, folders, uploads, downloads, and deletion.
- OAuth credentials remain managed by the Google Sign-In SDK; app tokens are not written to SQLite or logs.
- Colab API requests that receive HTTP 401 clear only the rejected token from the Google Identity token cache, silently request a replacement for the same saved account, and retry once. HTTP 403 remains a genuine missing-scope/permission condition.

## Multi-account behavior

Account email, display name, and Google subject ID are stored as non-secret metadata in SQLite. On Android, the native Google Identity AuthorizationClient receives the saved email as an explicit `Account(email, "com.google")` and requests the Colab scope. When the user previously granted that scope, Google returns a current access token without account selection or consent UI, including after the app process has restarted. Google Play services manages token expiry and renewal; the app never persists access or refresh tokens.

If Google reports that a saved account needs new consent, startup does not launch a pending authorization intent. That account is shown as unavailable for session inspection rather than falsely claiming that no Colab runtime exists. Interactive authorization remains limited to an explicit account-add or user-requested authorization flow. Removing an account from the app removes only its local metadata and does not revoke Google-wide access.

The native bridge also clears an individual rejected token from Google's cache after a Colab HTTP 401, allowing the next request to obtain a replacement for the same saved account.

## Requirements

- Flutter 3.32.8 (Dart 3.8.1) is the pinned Colab build toolchain; upgrade only with a reviewed checksum/revision change.
- Android 7.0 (API 24) or newer, required by Google Play services Auth 22.0.0; Android SDK and Java 17.
- Google Cloud project with the Colab API enabled.
- Android OAuth client registration and a Web application OAuth client ID.

## Google OAuth setup

Configured Google Cloud project: `fourth-fact-515800-c7`.

- Android package: `com.bulanramadhan.googlecolabmanager`.
- Android OAuth client: existing `Colab Manager Android`. Reuse the already registered signing certificate SHA-1; do not create a new OAuth client or signing identity. The build must validate the actual keystore fingerprint against the existing registration and stop on mismatch.
- Web OAuth client: `Colab Manager Web`.
- Colab API: existing project configuration; verify MCP server enablement and supported OAuth authentication before integration. Do not create a new OAuth client or project.
- OAuth audience: External / Testing, with the owner's Google account added as a test user.
- Colab scope: `https://www.googleapis.com/auth/colaboratory`.
- Web OAuth Client ID is a public identifier and is configured as the build script default. No client secret is stored in this repository.

The Web client ID is a public identifier and must refer to the existing `Colab Manager Web` client in project `fourth-fact-515800-c7`. For Android Google Sign-In, the existing Android client must match package `com.bulanramadhan.googlecolabmanager` and the already registered signing-certificate SHA-1 `D4:61:2F:51:53:85:01:80:93:93:2D:AB:2F:CE:F5:95:FB:F3:59:6B`. A build must calculate the actual certificate fingerprint and stop on mismatch; it must not generate or silently substitute a new keystore. Do not create replacement OAuth clients. If account selection returns `GoogleSignInExceptionCode.canceled`, verify the existing client registration and that the Web client belongs to the same project.

## Build and Colab workflow note

Legacy Termux Colab Manager wrapper entrypoints are retired historical artifacts, not supported operator workflows. `main.py` and `scripts/colab_manager.py` are retired entrypoints that now fail closed; do not run them. Do not use `colab-manager.sh`, `colab_manager.sh`, `colab exec`, or wrapper-based execution for new project work. Use the native Google Colab notebook/runtime workflow for authorized work. No replacement command is declared verified in this README. This section is a retirement notice, not a claim that an alternative build workflow has been verified.

## Build locally

The commands below are non-signing Flutter validation commands only, not a verified APK build workflow. Do not use a direct `flutter run` or `flutter build` command for distributable APKs because it may select a different local debug/release signing identity. Use only the guarded build script after its signing checks are verified. These commands do not authorize creating a new keystore or OAuth client.

```bash
flutter pub get
flutter analyze
flutter test
```

Android platform scaffold is checked in. If Flutter reports missing wrapper/platform metadata, regenerate the Android platform files using the Flutter SDK and review the diff before committing.

## API references

- [Colab API reference](https://developers.google.com/colab/api/reference/rest)
- [Runtime resource](https://developers.google.com/colab/api/reference/rest/v1beta/runtimes)
- [Google Sign-In Flutter package](https://pub.dev/packages/google_sign_in)

Runtime execution uses the Jupyter server connection information returned by the Colab API. Runtime proxy credentials are short-lived and must be refreshed; they must never be logged or committed.

## Branch policy

Development continues on feature branches. `main` remains the stable release branch and is updated only after implementation, security review, device testing, and release verification.


## Multi-account sessions and Drive manager

- Accounts is a management-only screen: add and remove Google accounts; there is no global active-user selector.
- Sessions lists Colab runtimes grouped by account. Choose an account only when creating a new runtime.
- Adding an account authorizes Colab and checks/mounts Drive on that account's existing runtimes. New runtimes also attempt an automatic Drive mount.
- Drive & Files combines three sources: Google Drive mounts (`/content/drive/MyDrive`) from every account/runtime, Colab Local (`/content`) for every active runtime, and a user-selected Android Local folder.
- Colab Local is the runtime's existing temporary disk and does not need a separate mount. Google Drive is checked/mounted before its browser opens.
- Copy a file in any source, open another source, and use Paste. File transfers use an in-memory clipboard; recursive folder copy and large streaming transfers are not implemented yet.
- Google Sign-In SDK account handles are process-scoped. After an app restart, Google may restore only one identity; other saved accounts may need to be reactivated through Google's native account chooser before their sessions and Drives can be queried.
- The app does not automatically create a Colab runtime just to mount Drive, because starting compute can consume account quota. Drive mounting is deferred until a runtime exists.


## Projects workspace

The former Tasks navigation entry is now Projects. Projects are stored locally in app-private storage and indexed in SQLite.

- Create, rename, open, and delete projects.
- Each project has its own nested file and folder tree.
- Create, rename, edit, and delete files and folders inside a project.
- Import multiple files at once from Android device storage into the currently open project folder. Existing filenames are never overwritten; duplicate-name files are skipped and summarized.
- Clone a GitHub repository into a project, including its tracked file tree and binary file contents. Public repositories can be cloned without a token; private repositories require a GitHub token supplied for that operation.
- Open text files in the built-in monospace source editor and save changes directly to the project file.
- Execute .py and .ipynb files either locally on Android using the embedded Chaquopy Python 3.13 runtime, or remotely on an active Colab runtime. Both modes execute directly from the project workspace and use its root as the working directory.
- Local notebook execution runs code cells in order and skips Markdown cells. Standard Python syntax, the Python standard library, and interactive input() are supported; each input() call opens an in-app dialog and pauses execution until a response is submitted. IPython/Jupyter magics, rich notebook display, and third-party packages are not bundled by default. Use Colab for notebook features or packages which require the hosted Jupyter environment.
- Local scripts execute with the app's Android permissions. Only run code you trust.
- Project metadata uses SQLite schema version 3. The migrations add project records, last-synced commit metadata, and per-file Git blob baselines without dropping existing account or task records.

The built-in editor includes extension-aware syntax highlighting for Dart, Python, JavaScript/TypeScript, Java/Kotlin, Rust, Go, C/C++, Ruby, PHP, Bash, JSON, YAML, TOML, INI, SQL, HTML/XML, CSS, and Markdown; line numbers with synchronized scrolling; automatic indentation and bracket pairing; find/replace; go-to-line navigation; adjustable text size; comment toggling; indent/outdent; duplicate/delete line; keyboard shortcuts; cursor position; and unsaved-change protection. Runnable Python and notebook files offer both Run Locally and Run on Colab. The local engine is bundled for arm64-v8a devices and increases APK size; it does not require Termux or a network connection for standard-library scripts. GitHub Pull now fetches the selected branch, applies added/updated/deleted tracked files, and compares local files against the last cloned/pulled Git blob baseline. Local-only edits are preserved; simultaneous local/remote changes and path collisions are reported as conflicts instead of being overwritten. Projects cloned by an older app version have no per-file baseline, so files that differ from the remote copy are conservatively preserved and reported as conflicts on the first Pull; files already matching the remote copy are adopted as the new baseline. GitHub credentials are requested for each private-repository operation and are not stored. Commit and Push are intentionally out of scope.


## AI Self-Healing Colab Sessions

The app now includes a guarded recovery foundation for remote Colab execution. When a Jupyter/API transport failure occurs, it can check whether the selected runtime still exists and refresh its short-lived connection information. It never automatically reruns user code. Creating replacement compute is opt-in and requires a selected eligible runtime specification.

See [AI Self-Healing Sessions](docs/AI_SELF_HEALING_SESSIONS.md) for the no-VPS architecture, recovery behavior, limitations, and remaining MCP integration work. The MCP server and authenticated external AI transport are not implemented yet.


## Backend execution queue progress

The backend feature branch stores each job's source URI and execution mode (SQLite schema v6), atomic worker claims with fencing nonces (v7), and verified multi-account links (v8). It runs a lifecycle-managed single-attempt worker with Jupyter interrupt cancellation and startup reconciliation of orphaned claims to UNKNOWN. Colab `.py`/`.ipynb` execution uses a Jupyter WebSocket client; ambiguous transport failures become `unknown` and are never automatically replayed. Worker state transitions are written to the durable event journal. See [execution queue semantics](docs/BACKEND_EXECUTION_QUEUE.md), [Colab adapter boundaries](docs/BACKEND_COLAB_ADAPTERS.md), and [the feature roadmap](docs/FEATURE_ROADMAP.md). New backend tests are authored but not executed; this is not a backend completion claim.

The Colab runtime adapter requires the existing Google OAuth client to request the full `https://www.googleapis.com/auth/colaboratory` scope for runtime inventory/lifecycle operations. Runtime creation validates account eligibility and requires a UUIDv4 request ID. Quota and failed-precondition responses are preserved and are never used as a reason to switch accounts.

Colab output is now journaled as bounded `execution.output` events. Interactive `input()` prompts are emitted to the authenticated event WebSocket and can be answered only by principals with `executions:stdin` scope and account access; input values are never journaled and prompts expire after 120 seconds.

Executions that remain `UNKNOWN` after a crash can now be reconciled only through an explicit evidence-backed API decision (`succeeded`, `failed`, or `cancelled`). The reconciliation is audited in SQLite; it never requeues or replays the code.

Colab file transfer now has streaming endpoints: downloads use HTTP Range, uploads are spooled locally and sent as sequential 8 MiB Colab chunks with a final `chunk=-1`, and both are capped at 2 GiB. Buffered downloads remain capped at 40 MiB. Persistent resumable upload sessions across backend restarts and transfer checkpoints are still open.

The observability core now persists account-scoped traces/spans, metrics, and execution checkpoints in SQLite. Execution workers automatically record claim/terminal checkpoints, execution spans, and duration histograms; authenticated APIs allow other platform adapters to ingest/query telemetry with account isolation and redaction. AI diagnosis/repair orchestration remains a separate integration milestone.
