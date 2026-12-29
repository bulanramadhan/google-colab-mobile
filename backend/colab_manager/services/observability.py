"""Account-scoped observability ingestion and query service."""

from __future__ import annotations

from typing import Sequence

from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.observability.telemetry import (
    CheckpointInput, CheckpointRecord, MetricInput, MetricRecord,
    ObservabilityRepository, SpanInput, SpanRecord,
)
from colab_manager.security.policy import AuthorizationPolicy
from colab_manager.security.principal import Principal
from colab_manager.storage.repositories import ExecutionRepository


class ObservabilityService:
    def __init__(
        self,
        repository: ObservabilityRepository,
        executions: ExecutionRepository,
        policy: AuthorizationPolicy | None = None,
    ) -> None:
        self._repository = repository
        self._executions = executions
        self._policy = policy or AuthorizationPolicy()

    def record_span(self, principal: Principal, span: SpanInput) -> SpanRecord:
        self._policy.require_scope(principal, "observability:write")
        if not span.account_id:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Account-scoped telemetry requires account_id.")
        self._policy.require_account_access(principal, span.account_id)
        return self._repository.record_span(span)

    def record_metric(self, principal: Principal, metric: MetricInput) -> MetricRecord:
        self._policy.require_scope(principal, "observability:write")
        if not metric.account_id:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Account-scoped metrics require account_id.")
        self._policy.require_account_access(principal, metric.account_id)
        return self._repository.record_metric(metric)

    def record_checkpoint(self, principal: Principal, checkpoint: CheckpointInput) -> CheckpointRecord:
        self._policy.require_scope(principal, "observability:write")
        execution = self._executions.get(checkpoint.execution_id)
        if execution is None:
            raise BackendError(ErrorCode.NOT_FOUND, "Execution for checkpoint was not found.")
        if checkpoint.account_id != execution.account_id:
            raise BackendError(ErrorCode.PERMISSION_DENIED, "Checkpoint account does not own the execution.")
        self._policy.require_account_access(principal, execution.account_id)
        return self._repository.record_checkpoint(checkpoint)

    def list_spans(
        self, principal: Principal, account_id: str, trace_id: str, *, limit: int = 100
    ) -> Sequence[SpanRecord]:
        self._policy.require_scope(principal, "observability:read")
        self._policy.require_account_access(principal, account_id)
        return self._repository.list_spans(account_id, trace_id, limit=limit)

    def list_metrics(
        self, principal: Principal, account_id: str, *, name: str | None = None, limit: int = 500
    ) -> Sequence[MetricRecord]:
        self._policy.require_scope(principal, "observability:read")
        self._policy.require_account_access(principal, account_id)
        return self._repository.list_metrics(account_id, name=name, limit=limit)

    def list_checkpoints(
        self, principal: Principal, account_id: str, execution_id: str, *, limit: int = 100
    ) -> Sequence[CheckpointRecord]:
        self._policy.require_scope(principal, "observability:read")
        self._policy.require_account_access(principal, account_id)
        execution = self._executions.get(execution_id)
        if execution is None:
            raise BackendError(ErrorCode.NOT_FOUND, "Execution was not found.")
        if execution.account_id != account_id:
            raise BackendError(ErrorCode.PERMISSION_DENIED, "Execution belongs to another account.")
        return self._repository.list_checkpoints(account_id, execution_id, limit=limit)
