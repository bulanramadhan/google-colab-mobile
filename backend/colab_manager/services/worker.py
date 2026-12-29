"""Single-attempt execution worker with conservative crash semantics."""

from __future__ import annotations

import logging
from threading import Event, Thread
from typing import Protocol

from colab_manager.core.contracts import ExecutionClaim, ExecutionMode, ExecutionSummary, ExecutionState
from colab_manager.observability.events import EventInput, EventJournal, EventSeverity
from colab_manager.storage.repositories import ExecutionRepository


class ExecutionAdapter(Protocol):
    """Platform-specific executor. It must not retry a submitted job implicitly."""

    def execute(self, execution: ExecutionSummary) -> None: ...


class ExecutionWorker:
    """Claims at most one queued job per call and never replays ambiguous work."""

    def __init__(
        self,
        repository: ExecutionRepository,
        adapter: ExecutionAdapter,
        *,
        event_journal: EventJournal | None = None,
    ) -> None:
        self._repository = repository
        self._adapter = adapter
        self._events = event_journal

    def _emit(self, claim: ExecutionClaim, event_type: str, severity: EventSeverity, **payload) -> None:
        if self._events is None:
            return
        self._events.append(EventInput(
            event_type=event_type,
            severity=severity,
            source_id=claim.worker_id,
            account_id=claim.execution.account_id,
            trace_id=claim.execution.execution_id,
            payload={
                "execution_id": claim.execution.execution_id,
                "worker_id": claim.worker_id,
                **payload,
            },
        ))

    def run_once(self, worker_id: str) -> ExecutionSummary | None:
        claim: ExecutionClaim | None = self._repository.claim_next(worker_id)
        if claim is None:
            return None
        execution = claim.execution
        try:
            self._emit(claim, "execution.claimed", EventSeverity.INFO, state="running")
        except Exception:
            # Do not execute code when the durable start checkpoint cannot be recorded.
            return self._repository.mark_claim_unknown(
                execution.execution_id, claim.claim_token
            )
        if not execution.source_uri or execution.mode is None:
            result = self._repository.finish_claim(
                execution.execution_id, claim.claim_token, ExecutionState.FAILED
            )
            self._safe_emit(claim, "execution.failed", EventSeverity.ERROR, reason="missing_execution_payload")
            return result
        try:
            self._adapter.execute(execution)
        except KnownExecutionFailure as exc:
            result = self._repository.finish_claim(
                execution.execution_id, claim.claim_token, ExecutionState.FAILED
            )
            self._safe_emit(
                claim, "execution.failed", EventSeverity.ERROR,
                failure_type=type(exc).__name__,
            )
            return result
        except Exception as exc:
            result = self._repository.mark_claim_unknown(
                execution.execution_id, claim.claim_token
            )
            self._safe_emit(
                claim, "execution.unknown", EventSeverity.WARNING,
                failure_type=type(exc).__name__,
            )
            return result
        result = self._repository.finish_claim(
            execution.execution_id, claim.claim_token, ExecutionState.SUCCEEDED
        )
        self._safe_emit(claim, "execution.succeeded", EventSeverity.INFO)
        return result

    def _safe_emit(self, claim, event_type, severity, **payload) -> None:
        try:
            self._emit(claim, event_type, severity, **payload)
        except Exception:
            # Execution state is already committed. A failed telemetry write must
            # not turn a completed user job into a retryable execution.
            return


class KnownExecutionFailure(Exception):
    """Raised only when the adapter can prove the execution did not succeed."""


class ExecutionWorkerLoop:
    """Lifecycle-managed polling thread; in-flight work is never requeued on stop."""

    def __init__(
        self,
        worker: ExecutionWorker,
        worker_id: str,
        *,
        poll_interval_seconds: float = 1.0,
        join_timeout_seconds: float = 30.0,
    ) -> None:
        if not worker_id or not worker_id.strip():
            raise ValueError("worker_id must be non-empty")
        if poll_interval_seconds <= 0 or join_timeout_seconds <= 0:
            raise ValueError("Worker loop timing values must be positive")
        self._worker = worker
        self._worker_id = worker_id
        self._poll_interval = poll_interval_seconds
        self._join_timeout = join_timeout_seconds
        self._stop_event = Event()
        self._thread: Thread | None = None
        self._started_once = False
        self._logger = logging.getLogger("colab_manager.execution_worker")

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        if self._started_once:
            raise RuntimeError("Execution worker loop cannot be restarted after shutdown.")
        self._started_once = True
        self._stop_event.clear()
        self._thread = Thread(
            target=self._run,
            name=f"gcm-worker-{self._worker_id}",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        if self._thread is None:
            return
        self._stop_event.set()
        self._thread.join(timeout=self._join_timeout)
        if self._thread.is_alive():
            raise RuntimeError("Execution worker did not stop before the configured deadline.")
        self._thread = None

    def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                result = self._worker.run_once(self._worker_id)
            except Exception as exc:
                self._logger.error("Execution worker cycle failed (%s).", type(exc).__name__)
                result = None
            if result is None:
                self._stop_event.wait(self._poll_interval)


class ModeDispatchExecutionAdapter:
    """Routes jobs to the local or Colab executor without retrying either."""

    def __init__(self, local_adapter: ExecutionAdapter, colab_adapter: ExecutionAdapter) -> None:
        self._adapters = {
            ExecutionMode.LOCAL: local_adapter,
            ExecutionMode.COLAB: colab_adapter,
        }

    def execute(self, execution: ExecutionSummary) -> None:
        adapter = self._adapters.get(execution.mode)
        if adapter is None:
            raise KnownExecutionFailure("Execution mode has no configured adapter.")
        adapter.execute(execution)
