# Architecture

## Product direction

Google Colab Manager is a standalone Android application. It must not require Termux to be installed or running.

## Client

- Flutter + Material 3 for Android UI.
- System theme by default, with Light and Dark support.
- Feature-first folder layout under `lib/features/`.
- SQLite stores non-secret account metadata and task history.
- Google Sign-In SDK owns OAuth credential lifecycle through Android's supported identity stack; the app does not duplicate or persist access tokens.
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
