"""Authorized runtime inventory service with account-scoped caching."""

from __future__ import annotations

from typing import Sequence

from colab_manager.core.contracts import RuntimeSummary, RuntimeSpecSummary
from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.runtime.providers import RuntimeInventoryProvider
from colab_manager.security.policy import AuthorizationPolicy
from colab_manager.security.principal import Principal
from colab_manager.storage.runtime_repository import RuntimeRepository


class LocalRuntimeService:
    """Refreshes runtime metadata through a provider and persists safe summaries."""

    def __init__(
        self,
        repository: RuntimeRepository,
        provider: RuntimeInventoryProvider,
        policy: AuthorizationPolicy | None = None,
    ) -> None:
        self._repository = repository
        self._provider = provider
        self._policy = policy or AuthorizationPolicy()

    def list_runtimes(self, principal: Principal, account_id: str) -> Sequence[RuntimeSummary]:
        self._policy.require_scope(principal, "runtimes:read")
        self._policy.require_account_access(principal, account_id)
        runtimes = tuple(self._provider.list_runtimes(account_id))
        if any(runtime.account_id != account_id for runtime in runtimes):
            raise BackendError(
                ErrorCode.INTERNAL,
                "Runtime provider returned a resource outside the requested account.",
            )
        if any(not runtime.runtime_id.strip() or not runtime.state.strip() for runtime in runtimes):
            raise BackendError(ErrorCode.INTERNAL, "Runtime provider returned invalid runtime metadata.")
        self._repository.replace_for_account(account_id, runtimes)
        return runtimes

    def list_runtime_specs(
        self, principal: Principal, account_id: str
    ) -> Sequence[RuntimeSpecSummary]:
        self._policy.require_scope(principal, "runtimes:read")
        self._policy.require_account_access(principal, account_id)
        list_specs = getattr(self._provider, "list_runtime_specs", None)
        if not callable(list_specs):
            raise BackendError(ErrorCode.UNAVAILABLE, "Runtime specification discovery is not configured.")
        specs = tuple(list_specs(account_id))
        if any(not isinstance(spec, RuntimeSpecSummary) for spec in specs):
            raise BackendError(ErrorCode.INTERNAL, "Runtime provider returned invalid runtime specifications.")
        return specs

    def get_runtime(
        self, principal: Principal, account_id: str, runtime_id: str
    ) -> RuntimeSummary:
        self._policy.require_scope(principal, "runtimes:read")
        self._policy.require_account_access(principal, account_id)
        if not runtime_id.strip():
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Runtime ID must not be empty.")
        # Refresh the requested account only; never query a provider using an untrusted runtime ID alone.
        self.list_runtimes(principal, account_id)
        runtime = self._repository.get(account_id, runtime_id)
        if runtime is None:
            raise BackendError(ErrorCode.NOT_FOUND, "Runtime was not found.")
        return runtime
