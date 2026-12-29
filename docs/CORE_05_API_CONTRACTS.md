# CORE-05 — Versioned API contracts and compatibility policy

Status: **In Progress — v1 Pydantic models and compatibility policy implemented; 9 API tests pass in isolated Python 3.13.5 workspace**
Branch: `feature/core-api-contracts`
Depends on: CORE-01 domain contracts and SEC-02/SEC-03 authentication/authorization boundaries.

## Delivered

- Versioned API namespace at `colab_manager.api.v1`.
- Pydantic v2 models for account, project, runtime, execution create/read, generic responses, pagination, and safe API errors.
- Explicit conversion methods between API models and shared domain dataclasses.
- Request models are immutable and reject unknown fields.
- Response models are immutable and ignore additive fields for forward tolerance.
- Pydantic is an optional package extra (`pip install -e '.[api]'`); importing the base shared core does not require Pydantic.

## Compatibility policy

- REST paths use `/api/v1`; WebSocket event contracts use the same major-version policy.
- Additive optional response fields are allowed in v1. Existing field names, meanings, types, and requiredness are stable.
- Request models reject unknown fields to prevent misspelled or unsupported mutation arguments from being silently accepted.
- Removing/renaming fields, changing field meaning/type, changing authorization semantics, or incompatible enum changes require a new major API version.
- Response consumers should ignore unknown fields; clients must not infer permissions from response shape.
- Pagination cursors are opaque and must not be parsed or modified by clients.
- Error responses contain a stable request/correlation ID, machine-readable code, safe user-facing message, and retryable flag. They must never contain stack traces, tokens, raw provider bodies, notebook output, or private file content.
- API models are transport contracts only. Domain services remain the source of truth and enforce SEC-03 authorization.

## Dependency boundary

The Pydantic dependency is isolated to the API contracts extra. The platform-neutral core and storage modules remain standard-library-only. The Android embedded Python dependency matrix must verify whether the API extra is needed and supported before bundling it.

## Verification

9 API contract tests and the combined 38-test CORE suite passed in an isolated Python 3.13.5 workspace using branch source contents mirrored from GitHub. Editable installation with the optional `[api]` extra and Python compileall passed. Static analysis, Python 3.10 matrix, Chaquopy compatibility, and API server/client integration remain open. No API server, route, authentication middleware, or live client integration is implemented by CORE-05.
