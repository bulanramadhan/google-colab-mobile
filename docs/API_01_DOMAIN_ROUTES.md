# API-01 — Authenticated v1 domain routes

Status: **In Progress — account/project/execution routes implemented; runtime and real provider auth remain open**
Branch: feature/api-domain-routes

## Endpoints

- GET /api/v1/accounts and GET /api/v1/accounts/{account_id}
- GET /api/v1/projects?account_id=... and GET /api/v1/projects/{project_id}
- POST /api/v1/executions
- GET /api/v1/executions/{execution_id}
- POST /api/v1/executions/{execution_id}/cancel

## Security behavior

- All domain routes require an injected TokenVerifier and Bearer authentication.
- Route handlers delegate to service methods that enforce scopes and account ownership; routes do not make independent ownership decisions.
- Cross-account reads and execution actions are denied by the core services.
- API errors return safe request ID, stable code, message, and retryable flag; raw exception/context details are not exposed.
- Request models reject unknown fields and validation errors use a generic safe message.
- Execution submission requires a unique idempotency key and request fingerprint; identical retries return the same queued execution, altered retries conflict.
- Cancellation is allowed only while an execution is queued.

## Current limitations

- TokenVerifier is an injected contract; a real Google OAuth/session verifier is not implemented.
- Execution service persists queued records only; no runtime executes notebook code yet.
- No runtime list/connect APIs, project file APIs, upload/download routes, MCP endpoints, or task management endpoints are included.
- Source URI authorization is currently project/account scoped; canonical workspace path validation must be integrated before file operations.
- No rate limiting or remote TLS/peer transport is enabled.

## Verification

- 10 API domain route tests pass.
- Combined 89-test suite, editable [api,test] install, and Python compileall pass in isolated Python 3.13.5 workspace.
- No live OAuth, Android, Colab, or network tests were run.