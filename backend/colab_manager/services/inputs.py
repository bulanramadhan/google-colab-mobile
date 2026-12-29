"""Bounded interactive stdin broker for authenticated execution event streams."""

from __future__ import annotations

from dataclasses import dataclass, field
from threading import Condition, Lock
from typing import Protocol

from colab_manager.core.contracts import ExecutionState
from colab_manager.observability.events import EventInput, EventJournal, EventSeverity
from colab_manager.runtime.jupyter import JupyterExecutionCancelled, JupyterExecutionUnknown
from colab_manager.storage.repositories import ExecutionRepository


@dataclass(slots=True)
class _PendingInput:
    condition: Condition = field(default_factory=Condition)
    value: str | None = None
    completed: bool = False
    cancelled: bool = False


class ExecutionInputBroker:
    """One bounded stdin prompt per execution; input values are never journaled."""

    MAX_INPUT_BYTES = 64 * 1024
    MAX_PROMPT_CHARS = 4096

    def __init__(
        self,
        executions: ExecutionRepository,
        event_journal: EventJournal | None = None,
        *,
        timeout_seconds: float = 120.0,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("stdin timeout must be positive")
        self._executions = executions
        self._events = event_journal
        self._timeout = timeout_seconds
        self._pending: dict[str, _PendingInput] = {}
        self._lock = Lock()

    def request_input(self, execution_id: str, prompt: str) -> str:
        execution = self._executions.get(execution_id)
        if execution is None:
            raise JupyterExecutionUnknown("The execution no longer exists.")
        if execution.state is ExecutionState.CANCELLING or execution.state is ExecutionState.CANCELLED:
            raise JupyterExecutionCancelled()
        if execution.state is not ExecutionState.RUNNING:
            raise JupyterExecutionUnknown("The execution is not accepting interactive input.")
        pending = _PendingInput()
        with self._lock:
            if execution_id in self._pending:
                raise JupyterExecutionUnknown("An interactive input prompt is already pending.")
            self._pending[execution_id] = pending
        try:
            self._emit_prompt(execution_id, execution.account_id, prompt)
            with pending.condition:
                ready = pending.condition.wait_for(
                    lambda: pending.completed or pending.cancelled,
                    timeout=self._timeout,
                )
                if not ready:
                    raise JupyterExecutionUnknown("Interactive input timed out before a reply arrived.")
                if pending.cancelled:
                    raise JupyterExecutionCancelled()
                return pending.value or ""
        finally:
            with self._lock:
                if self._pending.get(execution_id) is pending:
                    self._pending.pop(execution_id, None)

    def submit_input(self, execution_id: str, value: str) -> None:
        if not isinstance(value, str) or len(value.encode("utf-8")) > self.MAX_INPUT_BYTES:
            raise ValueError("stdin value exceeds the configured 64 KiB limit")
        with self._lock:
            pending = self._pending.get(execution_id)
        if pending is None:
            raise LookupError("No interactive input prompt is pending for this execution.")
        with pending.condition:
            if pending.cancelled or pending.completed:
                raise LookupError("The interactive input prompt is no longer pending.")
            pending.value = value
            pending.completed = True
            pending.condition.notify_all()

    def cancel_execution(self, execution_id: str) -> None:
        with self._lock:
            pending = self._pending.get(execution_id)
        if pending is None:
            return
        with pending.condition:
            pending.cancelled = True
            pending.condition.notify_all()

    def _emit_prompt(self, execution_id: str, account_id: str, prompt: str) -> None:
        if self._events is None:
            return
        try:
            self._events.append(EventInput(
                event_type="execution.stdin_requested",
                severity=EventSeverity.INFO,
                source_id="colab-jupyter",
                account_id=account_id,
                trace_id=execution_id,
                payload={
                    "execution_id": execution_id,
                    "prompt": prompt[: self.MAX_PROMPT_CHARS],
                },
            ))
        except Exception:
            # Telemetry failure must not deadlock an interactive kernel.
            return
