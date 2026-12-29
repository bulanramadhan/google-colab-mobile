# Historical Android baseline roadmap

> This document records work completed before the current multi-platform Phase 0 plan. Its checked items describe the existing Android/Colab baseline only; they do not certify the new architecture/security plan, authorize new work, or override the current gate in `FEATURE_ROADMAP.md` and `PLAN_AUDIT_REPORT.md`.

## Milestone 1 — Android foundation
- [x] [RETIRED — historical only] Legacy interactive Termux CLI companion (not a supported operator workflow)
- [x] [RETIRED — historical only] Legacy Termux execution implementation; do not invoke `main.py`, `scripts/colab_manager.py`, `colab-manager.sh`, or `colab exec`
- [x] Run remote Bash as a subprocess so the Colab Jupyter kernel remains alive and exit status is propagated
- [x] Flutter application entry point
- [x] Material 3 light/dark themes and responsive navigation
- [x] Dashboard and feature pages
- [x] SQLite repositories for account metadata and task records
- [x] Google Sign-In SDK credential lifecycle (no duplicate app token storage)
- [x] Save selected Google account before requesting optional Colab API consent, so a canceled scope prompt does not discard the account
- [x] [Historical implementation note] Persisted Android debug signing keystore; current policy requires validating the actual certificate against the fixed registered SHA-1 and forbids silent keystore recreation
- [ ] Verify the existing signing certificate matches the already registered Android OAuth SHA-1; do not create or replace OAuth clients/keystores
- [x] Persisted appearance preference
- [x] Android Gradle/manifest/Kotlin activity scaffold
- [x] Initial widget test source
- [x] Add script to generate missing Gradle wrapper files without overwriting Android app configuration
- [x] Fix Colab staging filter so `lib/core/models/` is included in transferred Flutter source
- [x] Connect persisted theme preference to MaterialApp and AppShell settings controls
- [x] Fix task-runner dialog future type caught by first Colab static-analysis pass
- [x] Add missing runtime-model import to Colab API test
- [x] Resolve all analyzer info diagnostics: conditional blocks and async BuildContext guards
- [x] Re-run `flutter analyze`: clean; stabilize dashboard widget test for its indeterminate loading indicator and duplicate Sessions labels
- [x] Re-run `flutter analyze`: clean; stabilize widget test assertions
- [x] Fix Android build toolchain: pin JDK 17 and NDK 27.0.12077973
- [ ] Verify Flutter test suite output from the successful build run
- [ ] Verify runtime creation, execution, and Drive mount against a real Google account
- [x] Add repeatable local/Colab APK build script
- [x] Add a native Python equivalent of the Android APK build script with matching bootstrap, signing, verification, and Drive backup behavior
- [x] Add automatic Flutter 3.32.8 / Java 17+ / Android SDK 35 bootstrap for fresh Colab runtimes
- [x] Convert Colab toolchain initialization from Bash to native Python (`scripts/setup_colab_android.py`) and remove build-time dependency on the shell bootstrap
- [ ] Run setup_colab_android.py and build_android.py in a fresh Colab runtime to verify the Python-only workflow
- [x] [Historical workflow only] Staged Flutter source from Termux through the retired Colab CLI wrapper; not supported for current operations
- [x] Copy generated APK and SHA-256 checksum to mounted Google Drive
- [x] Execute debug APK build successfully in Colab; APK generated and copied to Google Drive
- [ ] Install debug APK on a device

### Latest verified debug build
- Version: `0.1.0+1`
- Artifact: `dist/GoogleColabManager-0.1.0+1-debug.apk`
- SHA-256: `91e950e3b16b17cfcdb4015cd68a5537131f3f0960717f328ad6b4ca1b181b57`
- Drive: `/content/drive/MyDrive/colab-projects/google-colab-mobile/builds/GoogleColabManager-0.1.0+1-debug.apk`
- Remote exit code: `0`

## Milestone 2 — Official Colab API
- [x] Document official Colab v1beta runtime endpoints and OAuth scope
- [x] Implement HTTP transport, error mapping, runtime/spec models
- [x] Implement runtime list/get/create/delete and long-running operation polling
- [x] Native Google Sign-In integration and Colab scope authorization
- [x] Configure Google Cloud project, Android OAuth client, Web OAuth client, Colab API, scope, and test user
- [x] Set project Web OAuth Client ID as the default in the Colab build script
- [x] Connect session UI to the active Google identity
- [x] Add eligible runtime spec selector and destructive-action confirmation

## Milestone 3 — Runtime interaction
- [x] Refresh runtime proxy credentials before each remote execution
- [x] Jupyter kernel creation and WebSocket execution transport
- [x] Persist selected local script copies inside app support storage
- [x] Remote Drive browser with directory listing, folder creation, file upload, download, and delete
- [x] Streaming stdout/stderr and persisted task states
- [x] Mark stale running tasks as interrupted after app restart
- [x] User-initiated remote task cancellation via Jupyter kernel interrupt
- [x] Idempotent Drive mount flow and interactive Jupyter stdin prompt handling
- [x] Configurable auto-mount check before every remote task

## Task script sources

- [x] Add Python (.py) and Jupyter Notebook (.ipynb) files to Projects
- [x] Upload/import only supported Python and notebook files; Shell scripts are not executable
- [x] Import scripts by browsing public GitHub repositories
- [x] Support private GitHub repositories with a user-supplied Personal Access Token
- [x] Store imported scripts in app-private storage and create normal runnable task records
- [x] Keep GitHub credentials transient; do not persist the supplied token
- [ ] Verify Android upload and public/private GitHub import on device

## Milestone 4 — Quality and release
- [ ] Local persistence migration tests
- [x] API and remote Drive service unit tests with mocked HTTP
- [ ] OAuth and token security audit
- [ ] Device testing on Android
- [x] Optional local release keystore configuration and ignored template
- [ ] Configure a user-owned keystore and build signed APK
- [ ] Release notes and merge release-ready branch into main


## Multi-account and unified file manager update

- [x] Remove global account selection controls from Accounts; keep account management only
- [x] Query and display Colab runtimes grouped by connected Google account
- [x] Choose the Google account only in the New Session flow
- [x] Route runtime list/create/poll/stop calls through account-scoped OAuth token providers
- [x] Attempt Drive mount for existing runtimes after adding an account
- [x] Attempt Drive mount automatically after creating a new runtime
- [x] Discover Drive sources across accounts and runtimes
- [x] Add device-folder browsing, file copy, paste, and delete
- [x] Add in-memory file copy/paste between Drive browser instances and the device folder
- [ ] Verify multi-account session listing and automatic Drive mount on a physical Android device
- [ ] Verify Android Storage Access Framework folder browsing across device manufacturers
- [ ] Add recursive folder copy and background/streaming transfers for large files
- [ ] Resolve Google Sign-In process-restart limitation for multiple saved identities using supported SDK behavior


### Session labels and storage navigation

- [x] Add user-defined, device-persisted friendly labels for Colab sessions
- [x] Allow renaming existing sessions from the Sessions overflow menu
- [x] Show the runtime ID beneath its friendly label for troubleshooting
- [x] Add quick-switch shortcuts for every account/runtime Google Drive and Colab Local source
- [x] Include the owning Google account in quick-switch labels to distinguish sources
- [ ] Verify session labels and storage switching in the Android app

### Unified storage manager scope

- [x] Add a Colab Local browser for every active runtime, rooted at `/content`
- [x] Keep Google Drive browser rooted at `/content/drive/MyDrive` and verify/mount before opening
- [x] Present Android Local as a third storage source
- [x] Share file copy/paste clipboard across Google Drive, Colab Local, and Android Local
- [ ] Add recursive folder copy/move across storage sources
- [ ] Add streaming/background transfer for large files and transfer progress/cancel
- [ ] Run Flutter analyze/tests and verify file operations across all three storage types on device


## Projects workspace milestone

- [x] Replace the Tasks navigation destination with Projects
- [x] Add SQLite project metadata model/repository and schema v2/v3 migrations for Git sync baselines
- [x] Create, rename, open, and delete local projects
- [x] Add nested project folder/file browsing
- [x] Add create, rename, and delete operations for project files and folders
- [x] Add complete tracked-file GitHub repository import with binary blob support and progress reporting
- [x] Add built-in monospace source editor with save and unsaved-change protection
- [x] Add extension-aware syntax highlighting for Dart, Python, JavaScript/TypeScript, Java/Kotlin, Rust, Go, C/C++, Ruby, PHP, Bash, JSON, YAML, TOML, INI, SQL, HTML/XML, CSS, and Markdown
- [x] Add editor find/replace, go-to-line, adjustable font size, automatic indentation, bracket pairing, synchronized line-number gutter, comment toggling, indent/outdent, duplicate/delete line, keyboard shortcuts, and cursor status
- [x] Add unit tests for editor language detection
- [x] Add project-level GitHub Pull workflow only, including commit/blob baselines, staged downloads, remote additions/updates/deletions, local-edit preservation, and conflict reporting; Commit and Push are out of scope
- [ ] Optimize cloning for very large repositories and GitHub API rate limits
- [x] Add mocked GitHub Pull tests for remote updates/deletions, local edits, local deletions, and conflict preservation
- [ ] Add unit tests for project persistence, path safety, clone behavior, and editor saves
- [ ] Run Flutter analyze/tests and verify the Projects workflow on Android


### Dual execution for Projects

- [x] Bundle an on-device Python 3.13 interpreter with Chaquopy for Android ARM64
- [x] Add native Flutter-to-Python execution bridge with background execution thread
- [x] Execute project .py files locally with project-root working directory and local imports
- [x] Execute .ipynb code cells locally in order while skipping Markdown cells
- [x] Add a per-file execution choice for Run Locally or Run on Colab
- [x] Keep the existing Colab Jupyter execution path available
- [ ] Run Flutter analyze/tests and Android Gradle build with the embedded Python runtime
- [ ] Verify local .py execution, project-relative file access, notebook cell order, and error output on a physical ARM64 device
- [ ] Verify Colab execution still works from the Projects file chooser
- [ ] Add optional, ABI-compatible dependency packaging and a managed local Python package catalog
- [ ] Add interactive stdin, execution cancellation, and streaming output for local Python


## AI Self-Healing Colab Sessions

- [x] Add a recovery service that checks whether a disconnected runtime still exists
- [x] Refresh short-lived Jupyter connection information for an existing runtime
- [x] Require explicit opt-in and a selected eligible runtime specification before creating replacement compute
- [x] Add unit tests for reconnect, missing-runtime, opt-in replacement, and API failure decisions
- [x] Add an app setting to enable/disable automatic connection recovery
- [x] On remote Jupyter transport/API failures, check the selected runtime and refresh its connection data without automatically rerunning user code
- [x] Document the no-VPS recovery architecture and its limitations
- [ ] Run Flutter analyze and the full test suite after these changes
- [ ] Verify recovery against a real Colab runtime on Android
- [ ] Implement the MCP server and authenticated HTTPS transport hosted in Colab
- [ ] Bootstrap/restart MCP after a runtime reconnect or replacement
- [ ] Define an independent Android-to-AI control channel; without one, an external AI client cannot wake a stopped Colab-hosted MCP endpoint
- [ ] Add durable task checkpoints and user-approved resume behavior


## New multi-platform backend roadmap

The detailed, stable-ID roadmap is maintained in [FEATURE_ROADMAP.md](FEATURE_ROADMAP.md). The legacy Termux/Colab CLI workflow above is historical only and must not be run. The security audit requirements are maintained in [SECURITY_SHA_REGISTER.md](SECURITY_SHA_REGISTER.md). The architecture contract is maintained in [ARCHITECTURE_BLUEPRINT.md](ARCHITECTURE_BLUEPRINT.md).

Implementation status must stay synchronized with the README Kanban board. Do not mark planned work complete without code and verification evidence.
