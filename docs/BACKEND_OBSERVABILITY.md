# Backend observability core

The backend persists structured events, trace spans, metrics, and execution checkpoints. The core is shared by all platform adapters; each platform sends telemetry through the same authenticated account-scoped API.

## Data channels

- **Events:** the existing durable event journal carries lifecycle events, output chunks, request correlation, severity, source, account, and trace IDs.
- **Spans:** `telemetry_spans` stores trace/span IDs, parent span, source, name, status, start/end timestamps, and redacted attributes.
- **Metrics:** `telemetry_metrics` stores counter/gauge/histogram samples, units, dimensions, and observation time.
- **Checkpoints:** `execution_checkpoints` stores named execution states, bounded progress values, and redacted checkpoint payloads.

The execution worker writes a `claimed` checkpoint before dispatch and a terminal checkpoint after completion, cancellation, failure, or UNKNOWN transition. It also records an `execution.run` span and an `execution.duration` histogram sample. Telemetry failures never trigger a second execution attempt.

## API

All routes require a verified principal and account ownership.

- `POST /api/v1/observability/spans` — ingest a span (`observability:write`).
- `POST /api/v1/observability/metrics` — ingest a metric sample (`observability:write`).
- `POST /api/v1/observability/checkpoints?execution_id=...` — ingest an execution checkpoint (`observability:write`).
- `GET /api/v1/observability/spans?account_id=...&trace_id=...` — query spans (`observability:read`).
- `GET /api/v1/observability/metrics?account_id=...` — query metric samples (`observability:read`).
- `GET /api/v1/observability/executions/{execution_id}/checkpoints?account_id=...` — query execution checkpoints (`observability:read`).

All telemetry attributes/dimensions/payloads pass through the shared redactor and the 16 KiB event payload bound. Query limits are bounded. Checkpoints are tied to an existing execution and account. Cross-account reads/writes are rejected.

## Remaining integration gates

This provides the durable ingestion and query core, not a finished AI debugger. Android/Desktop/Web/CLI/Colab/MCP adapters still need to emit their own spans, metrics, and checkpoints. AI diagnosis, repair proposals, human approval gates, peer watchdog, retention/compaction policy, and end-to-end cross-platform observability acceptance remain open. MCP transport and frontend remain paused.
