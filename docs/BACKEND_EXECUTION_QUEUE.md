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
- A process crash can leave an item in running. It is not automatically returned to the queue. Recovery must reconcile the runtime/task state and explicitly decide whether the job can be safely submitted again.
- Claim tokens are internal worker data and are never part of REST response contracts.

## Current boundary

The queue, claim fencing, and one-attempt worker orchestration are implemented. Concrete Google Colab execution transport, live OAuth verification, and runtime-side reconciliation remain separate integration work. Do not describe the backend as complete until those adapters and the executable integration suite are verified.
