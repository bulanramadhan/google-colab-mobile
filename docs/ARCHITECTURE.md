# Architecture

## Product direction

Google Colab Manager is a standalone Android application. It must not require Termux to be installed or running.

## Client

- Flutter + Material 3 for Android UI.
- System theme by default, with Light and Dark support.
- Feature-first folder layout under `lib/features/`.
- SQLite stores non-secret account metadata and task history.
- Google Sign-In SDK owns OAuth credential lifecycle through Android's supported identity stack; the app does not duplicate or persist access tokens. Saved account metadata is stored in SQLite; SDK account handles are cached per account during the app process. Switching accounts must never call global `signOut()`.
- After process restart, Google Sign-In may restore only the last lightweight-authenticated identity. Selecting another saved account uses the native Google account chooser and verifies the returned Google account ID before any Colab request. Do not claim every account has a durable OAuth session unless the SDK can restore it.
- Each Colab operation must run under the explicitly selected account. Access tokens are never written to SQLite, preferences, files, or logs.
- The app calls the documented Google Colab v1beta REST API directly for runtime listing, specification discovery, creation, retrieval, and deletion.

## Official Colab API

Base URL: `https://colaboratory.googleapis.com/v1beta`

Required OAuth scope for runtime operations:
`https://www.googleapis.com/auth/colaboratory`

Documented resources:
- `GET /runtimes`
- `GET /runtimespecs`
- `POST /runtimes?requestId={uuid4}`
- `GET /runtimes/{runtimeId}`
- `DELETE /runtimes/{runtimeId}`

Runtime creation is a long-running operation. The client must poll the returned operation and display failures rather than treating the initial HTTP response as a successful runtime.

References:
- https://developers.google.com/colab/api/reference/rest
- https://developers.google.com/colab/api/reference/rest/v1beta/runtimes
- https://developers.google.com/colab/api/reference/rest/v1beta/runtimes/create

## Runtime execution and Drive

A Colab runtime exposes a Jupyter server through the API's output-only `connectionInfo`. The proxy token is short-lived and must be refreshed by calling `runtimes.get` before expiry.

Task execution uses a Jupyter kernel created on the selected runtime. Python and shell source files are encoded and sent as an execute_request over the Jupyter WebSocket protocol; stdout/stderr and input_request messages are handled by the app. A fresh runtime connection token is fetched before each execution. Kernels created by the app are shut down after the request. Drive mounting runs an idempotent `google.colab.drive.mount('/content/drive')` check through the same transport and can prompt the user for runtime-side authorization input. After mounting, the app uses the Jupyter Contents API for directory listing, folder creation, upload, download, and file deletion. All Contents API calls refresh the runtime proxy token and reject traversal segments. Never imply that a local task queue item is executing until the remote kernel acknowledges it.

## Authentication

- Request only the scopes required by enabled features.
- Use a supported native Google OAuth flow; do not embed client secrets.
- OAuth access/refresh tokens must never be written to SQLite, logs, or crash reports.
- Explicit account selection is required for each cloud operation.
- Handle revoked credentials and 401/403 responses with a reconnect flow.

## Security requirements

- No token values in logs, crash reports, or UI.
- Explicit account selection for every remote operation.
- Confirm destructive actions such as stopping a runtime or deleting an account.
- Do not persist Colab runtime proxy tokens longer than needed; they expire and must be refreshed.


## Multi-account sessions and Drive manager

- The Accounts screen is management-only: add, authorize, inspect, and remove connected accounts. It does not select a globally active account.
- Sessions queries Colab runtimes independently for each connected Google identity and labels every runtime with its owner. Account selection is presented only in the New Session flow.
- Colab API requests accept an account-scoped token provider. Runtime list, create, poll, and delete requests must use the same account identity.
- Drive sources are discovered by enumerating runtimes for every connected account. Each runtime exposes its own `/content/drive/MyDrive` mount.
- Adding an account requests Colab authorization and checks/mounts Drive on that account's existing runtimes. Newly created runtimes also attempt an automatic Drive mount.
- The app must not silently create a Colab runtime just to mount Drive; creating compute may consume account quota. If no runtime exists, Drive mounting is deferred until the user creates one.
- The Files screen combines Google Drive mounts (`/content/drive/MyDrive`) for every account/runtime, each runtime's Colab local filesystem rooted at `/content`, and a user-selected Android device folder. Colab Local is not a separate mount: it is the runtime's existing local filesystem and is usually ephemeral. File copy uses an in-memory clipboard so a file can be pasted between any open Drive, Colab Local, and Android Local source. OAuth and runtime proxy tokens are never stored in that clipboard.
- Google Sign-In account objects are process-scoped SDK handles. After an app restart the SDK may restore only one identity; other saved account metadata remains visible, but that account's cloud data cannot be queried until its identity is reactivated through the supported Google account chooser. Do not persist OAuth tokens to bypass this SDK lifecycle.
- Current file clipboard transfers are file-based and memory-backed; large files are limited by the Colab Contents upload limit. Directory copy across locations and background/streaming transfers remain future work.


### Unified storage locations

- Google Drive: each connected account, then every active runtime belonging to that account, browsed from `/content/drive/MyDrive`. The app attempts an idempotent Drive mount before opening this location.
- Colab Local: every active runtime from every connected account, browsed from `/content`. This is the runtime's local disk and requires no Drive mount; its contents are normally temporary and disappear when the runtime is deleted or reset.
- Android Local: a user-selected folder granted through Android's Storage Access Framework.
- File copy/paste uses the shared in-memory clipboard across these three storage types. Folder copy, recursive transfers, and streaming/background large-file transfers are not implemented yet.


## Projects workspace

- Projects metadata is stored in SQLite. Schema version 2 adds the `projects` table; schema version 3 adds `last_synced_commit` and the `project_sync_files` per-file blob-baseline table without dropping account or task data.
- Project source trees are stored in app-private storage under the application support directory. Each project has an independent root directory identified by a UUID.
- The Projects feature owns project CRUD and a nested local filesystem browser. File and folder operations must validate relative paths and must not follow symbolic links outside the project root.
- GitHub import uses the repository metadata/tree/blob API and writes every tracked blob under its original relative path. Private-repository credentials are transient and must not be persisted or logged. Repository tree truncation and unsupported blob formats must fail visibly rather than silently creating an incomplete project.
- The built-in editor edits text files in place, tracks unsaved changes, and writes only when the user saves. Binary files and oversized text files are not opened as source.
- The Tasks table and execution service remain in the codebase for compatibility; the primary navigation entry is now Projects.


## Git synchronization scope

- Initial repository import is performed by Clone.
- Ongoing synchronization is Pull-only: fetch the selected remote branch and apply remote changes into the local project workspace.
- Commit and Push workflows are intentionally not part of this application.
- A per-project `project_sync_files` table stores the Git blob SHA baseline for each tracked path, and `projects.last_synced_commit` stores the last fetched commit. Pull compares local Git blob hashes with that baseline before applying remote changes.
- Pull stages downloaded blobs before modifying the working tree. Clean remote updates are applied, clean remote deletions are removed, local-only edits are preserved, and simultaneous local/remote changes or unsafe path collisions are reported as conflicts. Conflicted paths retain their previous baseline so a later Pull cannot silently overwrite them.
- Projects created before sync baselines were introduced have no trustworthy per-file baseline; files that differ from the remote copy are conservatively preserved and reported as conflicts on the first Pull, while files already matching remote are adopted as the baseline.
- Private repository credentials must be transient, scoped to the request, and never persisted in project metadata or logs.


## Source editor

- The editor uses a custom `TextEditingController` to generate syntax-colored text spans without requiring a network service or remote parser.
- Language selection is based on the file extension. Supported families include Dart, Python, JavaScript/TypeScript, Java/Kotlin, Rust, Go, C/C++, Ruby, PHP, Bash, JSON, YAML, TOML, INI, SQL, HTML/XML, CSS, and Markdown/plain-text fallback.
- Editing tools include synchronized line-number scrolling, automatic indentation, paired brackets/quotes, find/replace, go-to-line, adjustable font size, comment toggling, indent/outdent, duplicate/delete line, keyboard shortcuts (Ctrl/Cmd+S, Ctrl/Cmd+F, Ctrl/Cmd+/, Ctrl/Cmd+D, Ctrl/Cmd+Shift+K, Ctrl/Cmd+L, and Tab), cursor position, and explicit save.
- Syntax colors use the active Material color scheme so the editor adapts to light and dark themes.
- This is lightweight lexical highlighting, not a full language server: diagnostics, autocomplete, symbol navigation, and formatter integration remain future work.


## Project execution engines

- The Projects file action offers two explicit execution targets: local Android Python and remote Google Colab. Only .py and .ipynb files are runnable; .sh is intentionally excluded.
- Local execution is provided by Chaquopy 17.2 with Python 3.13, packaged for the Android arm64-v8a ABI. The Kotlin local_python MethodChannel invokes the Python module on a dedicated single-thread executor so Python startup and script execution do not block Flutter's UI thread.
- The Python bridge executes a script with __name__ = __main__, adds the project root and script directory to sys.path, and uses the project root as the working directory. Standard output and standard error are captured and returned to the Flutter execution screen.
- Local notebooks are parsed as nbformat JSON. Markdown cells are skipped and code cells execute sequentially in a shared namespace; the final expression of each cell is rendered using repr. This is a lightweight Python notebook runner, not an IPython kernel: magic commands, rich display, interactive stdin, and third-party packages are not included by default.
- Local Python runs inside the app process with the app's Android permissions. It is not a security sandbox; users should execute only trusted source files. Local execution currently returns captured output after completion rather than streaming it.
- Colab execution continues to use the existing Colab API runtime selection and remote Jupyter kernel service. The local interpreter does not replace or alter Colab authentication or runtime management.
