"""Single-attempt execution worker with conservative crash/cancellation semantics."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from threading import Event, Lock, Thread
from typing import Protocol

from colab_manager.core.contracts import ExecutionClaim, ExecutionSummary, ExecutionState, ExecutionMode
from colab_manager.observability.events import EventInput, EventJournal, EventSeverity
from colab_manager.observability.telemetry import CheckpointInput, MetricInput, ObservabilityRepository, SpanInput
from colab_manager.storage.repositories import ExecutionRepository


class ExecutionAdapter(Protocol):
    """Platform-specific executor. It must not retry a submitted job implicitly."""

    def execute(self, execution: ExecutionSummary) -> None: ...


class ExecutionWorker:
    """Claims one job per call; ambiguous work is UNKNOWN and never auto-replayed."""

    def __init__(
        self,
        repository: ExecutionRepository,
        adapter: ExecutionAdapter,
        *,
        event_journal: EventJournal | None = None,
        observability: ObservabilityRepository | None = None,
    ) -> None:
        self._repository = repository
        self._adapter = adapter
        self._events = event_journal
        self._observability = observability
        self._active: dict[str, ExecutionClaim] = {}
        self._active_lock = Lock()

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

    def _safe_emit(self, claim, event_type, severity, **payload) -> None:
        try:
            self._emit(claim, event_type, severity, **payload)
        except Exception:
            # A telemetry write after state commit cannot make the job retryable.
            return

    def _record_checkpoint(
        self, claim: ExecutionClaim, name: str, state: str, progress: float, **payload
    ) -> None:
        if self._observability is None:
            return
        try:
            self._observability.record_checkpoint(CheckpointInput(
                execution_id=claim.execution.execution_id,
                account_id=claim.execution.account_id,
                source_id=claim.worker_id,
                name=name,
                state=state,
                progress=progress,
                payload=payload,
            ))
        except Exception:
            return

    def _record_span_and_metric(
        self, claim: ExecutionClaim, status: str, started: float, started_at: datetime, **attributes
    ) -> None:
        if self._observability is None:
            return
        ended = time.monotonic()
        started_at_value = started_at.isoformat()
        ended_at = datetime.now(timezone.utc).isoformat()
        duration_ms = max(0.0, (ended - started) * 1000.0)
        try:
            self._observability.record_span(SpanInput(
                account_id=claim.execution.account_id,
                trace_id=claim.execution.execution_id,
                span_id=claim.claim_token,
                parent_span_id=None,
                source_id=claim.worker_id,
                name="execution.run",
                status=status,
                started_at=started_at_value,
                ended_at=ended_at,
                attributes={
                    "execution_id": claim.execution.execution_id,
                    "mode": claim.execution.mode.value if claim.execution.mode else None,
                    **attributes,
                },
            ))
            self._observability.record_metric(MetricInput(
                account_id=claim.execution.account_id,
                source_id=claim.worker_id,
                name="execution.duration",
                metric_type="histogram",
                value=duration_ms,
                unit="ms",
                observed_at=ended_at,
                dimensions={"mode": claim.execution.mode.value if claim.execution.mode else "unknown", "status": status},
            ))
        except Exception:
            return

    def reconcile_orphaned_claims(self) -> int:
        """Mark RUNNING/CANCELLING rows from a previous single-process host UNKNOWN."""
        return self._repository.mark_orphaned_running_unknown()

    def cancel_running(self, execution_id: str) -> bool:
        """Interrupt an active platform adapter and fence the cancellation request."""
        with self._active_lock:
            claim = self._active.get(execution_id)
        if claim is None:
            return False
        cancel = getattr(self._adapter, "cancel", None)
        if not callable(cancel):
            return False
        try:
            accepted = cancel(execution_id)
        except Exception:
            return False
        if not accepted:
            return False
        updated = self._repository.request_cancel(execution_id, claim.claim_token)
        if updated is not None:
            self._safe_emit(claim, "execution.cancel_requested", EventSeverity.INFO)
            return True
        current = self._repository.get(execution_id)
        accepted_after_race = current is not None and current.state in (
            ExecutionState.CANCELLING, ExecutionState.CANCELLED, ExecutionState.UNKNOWN
        )
        if accepted_after_race:
            self._safe_emit(claim, "execution.cancel_requested", EventSeverity.INFO)
        return accepted_after_race

    def run_once(self, worker_id: str) -> ExecutionSummary | None:
        claim: ExecutionClaim | None = self._repository.claim_next(worker_id)
        if claim is None:
            return None
        execution = claim.execution
        with self._active_lock:
            self._active[execution.execution_id] = claim
        try:
            return self._run_claim(claim)
        finally:
            with self._active_lock:
                self._active.pop(execution.execution_id, None)

    def _run_claim(self, claim: ExecutionClaim) -> ExecutionSummary | None:
        execution = claim.execution
        started = time.monotonic()
        started_at = datetime.now(timezone.utc)
        try:
            self._emit(claim, "execution.claimed", EventSeverity.INFO, state="running")
        except Exception:
            # Do not execute code when the durable start checkpoint cannot be recorded.
            return self._repository.mark_claim_unknown(execution.execution_id, claim.claim_token)
        self._record_checkpoint(claim, "claimed", "running", 0.0)
        if not execution.source_uri or execution.mode is None:
            result = self._repository.finish_claim(
                execution.execution_id, claim.claim_token, ExecutionState.FAILED
            )
            self._safe_emit(claim, "execution.failed", EventSeverity.ERROR, reason="missing_execution_payload")
            self._record_checkpoint(claim, "failed", "failed", 1.0, reason="missing_execution_payload")
            self._record_span_and_metric(claim, "error", started, started_at, reason="missing_execution_payload")
            return result
        try:
            self._adapter.execute(execution)
        except ExecutionCancelled:
            result = self._repository.finish_claim(
                execution.execution_id, claim.claim_token, ExecutionState.CANCELLED
            )
            self._safe_emit(claim, "execution.cancelled", EventSeverity.INFO)
            self._record_checkpoint(claim, "cancelled", "cancelled", 1.0)
            self._record_span_and_metric(claim, "cancelled", started, started_at)
            return result
        except KnownExecutionFailure as exc:
            result = self._repository.finish_claim(
                execution.execution_id, claim.claim_token, ExecutionState.FAILED
            )
            self._safe_emit(
                claim, "execution.failed", EventSeverity.ERROR,
                failure_type=type(exc).__name__,
            )
            self._record_checkpoint(claim, "failed", "failed", 1.0, failure_type=type(exc).__name__)
            self._record_span_and_metric(claim, "error", started, started_at, failure_type=type(exc).__name__)
            return result
        except Exception as exc:
            result = self._repository.mark_claim_unknown(
                execution.execution_id, claim.claim_token
            )
            self._safe_emit(
                claim, "execution.unknown", EventSeverity.WARNING,
                failure_type=type(exc).__name__,
            )
            self._record_checkpoint(claim, "unknown", "unknown", 0.0, failure_type=type(exc).__name__)
            self._record_span_and_metric(claim, "unknown", started, started_at, failure_type=type(exc).__name__)
            return result
        result = self._repository.finish_claim(
            execution.execution_id, claim.claim_token, ExecutionState.SUCCEEDED
        )
        self._safe_emit(claim, "execution.succeeded", EventSeverity.INFO)
        self._record_checkpoint(claim, "succeeded", "succeeded", 1.0)
        self._record_span_and_metric(claim, "ok", started, started_at)
        return result


class KnownExecutionFailure(Exception):
    """Raised only when an adapter can prove the execution failed definitively."""


class ExecutionCancelled(Exception):
    """Raised when a running adapter confirms that the execution was interrupted."""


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
        # Single-process host assumption: claims left by the previous process are
        # ambiguous and are reconciled to UNKNOWN, never returned to the queue.
        reconcile = getattr(self._worker, "reconcile_orphaned_claims", None)
        if callable(reconcile):
            reconcile()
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
    """Routes jobs and cancellation to the configured local or Colab executor."""

    def __init__(self, local_adapter: ExecutionAdapter, colab_adapter: ExecutionAdapter) -> None:
        self._adapters = {
            ExecutionMode.LOCAL: local_adapter,
            ExecutionMode.COLAB: colab_adapter,
        }
        self._active_modes: dict[str, ExecutionMode] = {}
        self._active_lock = Lock()

    def execute(self, execution: ExecutionSummary) -> None:
        adapter = self._adapters.get(execution.mode)
        if adapter is None:
            raise KnownExecutionFailure("Execution mode has no configured adapter.")
        with self._active_lock:
            self._active_modes[execution.execution_id] = execution.mode
        try:
            adapter.execute(execution)
        finally:
            with self._active_lock:
                self._active_modes.pop(execution.execution_id, None)

    def cancel(self, execution_id: str) -> bool:
        with self._active_lock:
            mode = self._active_modes.get(execution_id)
        if mode is None:
            return False
        cancel = getattr(self._adapters[mode], "cancel", None)
        return bool(cancel(execution_id)) if callable(cancel) else False
