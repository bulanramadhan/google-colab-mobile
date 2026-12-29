"""Single-attempt execution worker with conservative crash semantics."""

from __future__ import annotations

from typing import Protocol

from colab_manager.core.contracts import ExecutionClaim, ExecutionSummary, ExecutionState
from colab_manager.storage.repositories import ExecutionRepository


class ExecutionAdapter(Protocol):
    """Platform-specific executor. It must not retry a submitted job implicitly."""

    def execute(self, execution: ExecutionSummary) -> None: ...


class ExecutionWorker:
    """Claims at most one queued job per call and never replays ambiguous work.

    A known execution failure is marked failed. Unexpected exceptions are treated
    as ambiguous because a remote runtime may have accepted code before transport
    failure; those attempts become UNKNOWN and require explicit reconciliation.
    """

    def __init__(self, repository: ExecutionRepository, adapter: ExecutionAdapter) -> None:
        self._repository = repository
        self._adapter = adapter

    def run_once(self, worker_id: str) -> ExecutionSummary | None:
        claim: ExecutionClaim | None = self._repository.claim_next(worker_id)
        if claim is None:
            return None
        execution = claim.execution
        if not execution.source_uri or execution.mode is None:
            return self._repository.finish_claim(
                execution.execution_id, claim.claim_token, ExecutionState.FAILED
            )
        try:
            self._adapter.execute(execution)
        except KnownExecutionFailure:
            return self._repository.finish_claim(
                execution.execution_id, claim.claim_token, ExecutionState.FAILED
            )
        except Exception:
            return self._repository.mark_claim_unknown(
                execution.execution_id, claim.claim_token
            )
        return self._repository.finish_claim(
            execution.execution_id, claim.claim_token, ExecutionState.SUCCEEDED
        )


class KnownExecutionFailure(Exception):
    """Raised only when the adapter can prove the execution did not succeed."""
