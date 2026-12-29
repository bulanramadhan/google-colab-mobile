"""Authorized Colab runtime lifecycle operations."""

from __future__ import annotations

from colab_manager.core.contracts import RuntimeSummary
from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.runtime.providers import RuntimeLifecycleProvider
from colab_manager.security.policy import AuthorizationPolicy
from colab_manager.security.principal import Principal
from colab_manager.storage.runtime_repository import RuntimeRepository


class ColabRuntimeLifecycleService:
    """Enforces scopes and account ownership before provider side effects."""

    def __init__(
        self,
        repository: RuntimeRepository,
        provider: RuntimeLifecycleProvider,
        policy: AuthorizationPolicy | None = None,
    ) -> None:
        self._repository = repository
        self._provider = provider
        self._policy = policy or AuthorizationPolicy()

    def create_runtime(
        self,
        principal: Principal,
        account_id: str,
        runtime_spec: dict,
        request_id: str,
    ) -> RuntimeSummary:
        self._policy.require_scope(principal, "runtimes:create")
        self._policy.require_account_access(principal, account_id)
        if not isinstance(runtime_spec, dict) or not runtime_spec:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "A runtime specification is required.")
        if not request_id or not request_id.strip() or len(request_id) > 128:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "A stable runtime request ID is required.")
        runtime = self._provider.create_runtime(
            account_id, runtime_spec, request_id=request_id
        )
        if runtime.account_id != account_id or not runtime.runtime_id.strip():
            raise BackendError(ErrorCode.INTERNAL, "Runtime provider returned an invalid account resource.")
        self._repository.upsert(runtime)
        return runtime

    def delete_runtime(
        self, principal: Principal, account_id: str, runtime_id: str
    ) -> None:
        self._policy.require_scope(principal, "runtimes:delete")
        self._policy.require_account_access(principal, account_id)
        if not runtime_id or not runtime_id.strip():
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Runtime ID must not be empty.")
        # Resolve account ownership locally before any destructive provider call.
        runtime = self._repository.get(account_id, runtime_id)
        if runtime is None:
            raise BackendError(ErrorCode.NOT_FOUND, "Runtime was not found for this account.")
        try:
            self._provider.delete_runtime(account_id, runtime_id)
        except BackendError as exc:
            if exc.code is not ErrorCode.NOT_FOUND:
                raise
            # Remote deletion is already complete; converge the local snapshot.
        self._repository.delete(account_id, runtime_id)
