"""Local service implementations with authorization enforced at service boundaries."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from dataclasses import replace
from datetime import datetime, timezone
from typing import Callable, Sequence

from colab_manager.core.contracts import (
    AccountSummary,
    ExecutionMode,
    ExecutionRequest,
    ExecutionState,
    ExecutionSummary,
    ProjectSummary,
)
from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.observability.events import EventInput, EventJournal, EventSeverity
from colab_manager.security.policy import AuthorizationPolicy
from colab_manager.security.principal import Principal
from colab_manager.services.inputs import ExecutionInputBroker
from colab_manager.storage.repositories import (
    AccountRepository,
    ExecutionRepository,
    ProjectRepository,
)
from colab_manager.storage.runtime_repository import RuntimeRepository


class LocalAccountService:
    def __init__(
        self,
        repository: AccountRepository,
        policy: AuthorizationPolicy | None = None,
    ) -> None:
        self._repository = repository
        self._policy = policy or AuthorizationPolicy()

    def list_accounts(self, principal: Principal) -> Sequence[AccountSummary]:
        self._policy.require_scope(principal, "accounts:read")
        accounts = (self._repository.get(account_id) for account_id in sorted(principal.account_ids))
        return tuple(account for account in accounts if account is not None)

    def get_account(self, principal: Principal, account_id: str) -> AccountSummary:
        self._policy.require_scope(principal, "accounts:read")
        self._policy.require_account_access(principal, account_id)
        account = self._repository.get(account_id)
        if account is None:
            raise BackendError(ErrorCode.NOT_FOUND, "Account was not found.")
        return account


class LocalProjectService:
    def __init__(
        self,
        repository: ProjectRepository,
        policy: AuthorizationPolicy | None = None,
    ) -> None:
        self._repository = repository
        self._policy = policy or AuthorizationPolicy()

    def list_projects(self, principal: Principal, account_id: str) -> Sequence[ProjectSummary]:
        self._policy.require_scope(principal, "projects:read")
        self._policy.require_account_access(principal, account_id)
        return self._repository.list_all(account_id)

    def get_project(self, principal: Principal, project_id: str) -> ProjectSummary:
        self._policy.require_scope(principal, "projects:read")
        project = self._repository.get(project_id)
        if project is None:
            raise BackendError(ErrorCode.NOT_FOUND, "Project was not found.")
        if project.account_id is None:
            raise BackendError(ErrorCode.PERMISSION_DENIED, "Project has no account owner.")
        self._policy.require_account_access(principal, project.account_id)
        return project


class LocalExecutionService:
    """Persists fully-described jobs; execution is delegated to an explicit worker."""

    def __init__(
        self,
        executions: ExecutionRepository,
        projects: ProjectRepository,
        policy: AuthorizationPolicy | None = None,
        running_canceller: Callable[[str], bool] | None = None,
        runtimes: RuntimeRepository | None = None,
        input_broker: ExecutionInputBroker | None = None,
        event_journal: EventJournal | None = None,
    ) -> None:
        self._executions = executions
        self._projects = projects
        self._policy = policy or AuthorizationPolicy()
        self._running_canceller = running_canceller
        self._runtimes = runtimes
        self._input_broker = input_broker
        self._events = event_journal

    def set_running_canceller(self, callback: Callable[[str], bool]) -> None:
        self._running_canceller = callback

    def submit(self, principal: Principal, request: ExecutionRequest) -> ExecutionSummary:
        self._policy.require_scope(principal, "executions:create")
        self._policy.require_account_access(principal, request.account_id)
        if (
            not request.idempotency_key
            or not request.idempotency_key.strip()
            or len(request.idempotency_key) > 128
            or not request.source_uri.strip()
        ):
            raise BackendError(
                ErrorCode.INVALID_ARGUMENT,
                "A valid idempotency key and source URI are required for execution submission.",
            )
        if request.mode is ExecutionMode.COLAB:
            if not request.runtime_id or not request.runtime_id.strip():
                raise BackendError(ErrorCode.INVALID_ARGUMENT, "A Colab runtime ID is required.")
            if self._runtimes is None:
                raise BackendError(ErrorCode.UNAVAILABLE, "Colab runtime ownership cannot be verified.")
            runtime = self._runtimes.get(request.account_id, request.runtime_id)
            if runtime is None:
                raise BackendError(ErrorCode.NOT_FOUND, "The selected Colab runtime is not owned by this account.")
            if runtime.state.upper() != "ACTIVE":
                raise BackendError(ErrorCode.CONFLICT, "The selected Colab runtime is not active.")

        project = self._projects.get(request.project_id)
        if project is None:
            raise BackendError(ErrorCode.NOT_FOUND, "Project was not found.")
        if project.account_id != request.account_id:
            raise BackendError(
                ErrorCode.PERMISSION_DENIED,
                "The requested project does not belong to the selected account.",
            )

        fingerprint = hashlib.sha256(
            json.dumps(
                {
                    "account_id": request.account_id,
                    "project_id": request.project_id,
                    "source_uri": request.source_uri,
                    "mode": request.mode.value,
                    "runtime_id": request.runtime_id,
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        existing = self._executions.find_by_idempotency_key(
            request.account_id, request.idempotency_key
        )
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise BackendError(
                    ErrorCode.CONFLICT,
                    "Idempotency key was already used for a different execution request.",
                )
            return existing

        timestamp = datetime.now(timezone.utc).isoformat()
        execution = ExecutionSummary(
            execution_id=str(uuid.uuid4()),
            account_id=request.account_id,
            project_id=request.project_id,
            runtime_id=request.runtime_id,
            state=ExecutionState.QUEUED,
            created_at=timestamp,
            updated_at=timestamp,
            idempotency_key=request.idempotency_key,
            request_fingerprint=fingerprint,
            source_uri=request.source_uri,
            mode=request.mode,
        )
        try:
            self._executions.save(execution)
        except sqlite3.IntegrityError as exc:
            existing = self._executions.find_by_idempotency_key(
                request.account_id, request.idempotency_key
            )
            if existing is not None and existing.request_fingerprint == fingerprint:
                return existing
            if existing is not None:
                raise BackendError(
                    ErrorCode.CONFLICT,
                    "Idempotency key was already used for a different execution request.",
                )
            raise BackendError(
                ErrorCode.CONFLICT,
                "Execution could not be queued because a related resource changed.",
            ) from exc
        return execution

    def get_execution(self, principal: Principal, execution_id: str) -> ExecutionSummary:
        self._policy.require_scope(principal, "executions:read")
        execution = self._executions.get(execution_id)
        if execution is None:
            raise BackendError(ErrorCode.NOT_FOUND, "Execution was not found.")
        self._policy.require_account_access(principal, execution.account_id)
        return execution

    def cancel(self, principal: Principal, execution_id: str) -> ExecutionSummary:
        self._policy.require_scope(principal, "executions:cancel")
        execution = self._executions.get(execution_id)
        if execution is None:
            raise BackendError(ErrorCode.NOT_FOUND, "Execution was not found.")
        self._policy.require_account_access(principal, execution.account_id)
        if execution.state is ExecutionState.QUEUED:
            cancelled = self._executions.cancel_queued(execution_id)
            if cancelled is not None:
                return cancelled
            # The worker may have claimed it between the read and atomic queued cancel.
            execution = self._executions.get(execution_id)
            if execution is None:
                raise BackendError(ErrorCode.NOT_FOUND, "Execution was not found.")
        if execution.state is ExecutionState.CANCELLING:
            return execution
        if execution.state is ExecutionState.RUNNING:
            if self._running_canceller is not None and self._running_canceller(execution_id):
                if self._input_broker is not None:
                    self._input_broker.cancel_execution(execution_id)
                updated = self._executions.get(execution_id)
                return updated or execution
            raise BackendError(
                ErrorCode.CONFLICT,
                "The active execution adapter could not accept cancellation.",
            )
        raise BackendError(
            ErrorCode.CONFLICT,
            "Only queued or running executions can be cancelled.",
        )


    def provide_input(self, principal: Principal, execution_id: str, value: str) -> ExecutionSummary:
        self._policy.require_scope(principal, "executions:stdin")
        execution = self._executions.get(execution_id)
        if execution is None:
            raise BackendError(ErrorCode.NOT_FOUND, "Execution was not found.")
        self._policy.require_account_access(principal, execution.account_id)
        if execution.state is not ExecutionState.RUNNING:
            raise BackendError(ErrorCode.CONFLICT, "Execution is not waiting for interactive input.")
        if self._input_broker is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Interactive stdin is not configured.")
        try:
            self._input_broker.submit_input(execution_id, value)
        except LookupError as exc:
            raise BackendError(ErrorCode.CONFLICT, "No stdin prompt is pending for this execution.") from exc
        except ValueError as exc:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, str(exc)) from exc
        return execution


    def reconcile_unknown(
        self,
        principal: Principal,
        execution_id: str,
        outcome: ExecutionState,
        evidence: str,
    ) -> ExecutionSummary:
        self._policy.require_scope(principal, "executions:reconcile")
        execution = self._executions.get(execution_id)
        if execution is None:
            raise BackendError(ErrorCode.NOT_FOUND, "Execution was not found.")
        self._policy.require_account_access(principal, execution.account_id)
        if execution.state is not ExecutionState.UNKNOWN:
            raise BackendError(ErrorCode.CONFLICT, "Only UNKNOWN executions can be reconciled.")
        if outcome not in (ExecutionState.SUCCEEDED, ExecutionState.FAILED, ExecutionState.CANCELLED):
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Reconciliation outcome must be terminal.")
        if not isinstance(evidence, str) or not 8 <= len(evidence.strip()) <= 2048:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Reconciliation evidence must contain 8 to 2048 characters.")
        result = self._executions.reconcile_unknown(
            execution_id, outcome, principal.actor_id, evidence.strip()
        )
        if result is None:
            raise BackendError(ErrorCode.CONFLICT, "Execution state changed before reconciliation.")
        if self._events is not None:
            try:
                self._events.append(EventInput(
                    event_type="execution.reconciled",
                    severity=EventSeverity.WARNING,
                    source_id="execution-reconciliation",
                    account_id=execution.account_id,
                    trace_id=execution_id,
                    payload={
                        "execution_id": execution_id,
                        "outcome": outcome.value,
                        "reconciled_by": principal.actor_id,
                    },
                ))
            except Exception:
                pass
        return result
