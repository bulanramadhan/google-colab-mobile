# Backend execution queue semantics

This document records the durable execution queue contract introduced with SQLite schema v6/v7.

## Persisted request

Every newly submitted execution stores its account, project, source URI, execution mode, optional Colab runtime ID, idempotency key, and canonical request fingerprint. The source and mode are required by a worker; old records created before schema v6 may not have them and are rejected by the worker rather than guessed.

## Claim protocol

- Workers claim one queued item atomically inside a SQLite BEGIN IMMEDIATE transaction.
- A random claim token fences completion updates. Only the worker holding the current token can finish or mark that attempt unknown.
- Claims transition queued -> running; duplicate workers cannot claim the same queued item.
- A known pre-execution rejection can be reported as failed.
- An unexpected exception is treated as ambiguous and becomes unknown. The backend does not infer that remote code did not run merely because a response was lost.
- On backend startup, any persisted RUNNING/CANCELLING claims from the previous single-process host are changed to UNKNOWN and their fencing tokens are cleared. They are never automatically returned to the queue. This startup reconciliation assumes one backend worker process per SQLite database; multi-process workers are not supported yet.
- Queued cancellation is an atomic QUEUED -> CANCELLED update. Running cancellation requests a platform interrupt and transitions RUNNING -> CANCELLING; the worker records CANCELLED only after the adapter confirms interruption. If the kernel outcome is ambiguous, the execution becomes UNKNOWN.
- Claim tokens are internal worker data and are never part of REST response contracts.

## Current boundary

The queue, claim fencing, one-attempt worker orchestration, lifecycle-managed polling loop, and worker event-journal checkpoints are implemented. The Colab execution adapter now runs Python scripts and notebook code cells over Jupyter WebSocket, with stdin/output callbacks; it never resubmits an ambiguous request. Kernel cancellation and conservative startup crash reconciliation are implemented. A manual/operator reconciliation workflow for UNKNOWN outcomes, bounded output events and authenticated stdin replies are now wired through the event WebSocket. Full output backpressure/chunking, UI acceptance, multi-process worker leases, and actual Colab acceptance remain open. Do not describe the backend as complete until the full suite and live integration gates are verified.

## Output and interactive stdin

Colab Jupyter output callbacks append bounded execution.output events to the durable event journal. Text output is split into 1,800-character chunks; oversized non-text output is represented by a truncated preview to stay within the journal's 16 KiB payload limit. Telemetry failures do not alter kernel execution. The authenticated /api/v1/events WebSocket accepts stdin commands only for principals with executions:stdin scope and account ownership. Interactive prompts emit execution.stdin_requested events with prompts capped at 1,800 characters. Input values are bounded to 64 KiB, are not written to the event journal, and expire after 120 seconds. Cancellation wakes a pending stdin request and interrupts the kernel. The UI must reconnect with its event cursor and resend input only when a matching prompt is still pending; the backend never replays code.

## Evidence-backed UNKNOWN reconciliation

An UNKNOWN execution can be reconciled by an authenticated principal with executions:reconcile scope and account ownership. The caller must provide one terminal outcome (succeeded, failed, or cancelled) and 8–2,048 characters of evidence. The backend records the actor, account, outcome, evidence, and timestamp in execution_reconciliations, then changes UNKNOWN to the selected terminal state in one SQLite transaction. Repeated or conflicting decisions are rejected. This API does not offer a retry or requeue operation.
