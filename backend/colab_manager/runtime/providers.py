"""Provider boundary for Colab runtime inventory and lifecycle operations."""

from __future__ import annotations

from typing import Protocol, Sequence

from colab_manager.core.contracts import ColabRuntimeConnection, RuntimeSummary, RuntimeSpecSummary


class RuntimeInventoryProvider(Protocol):
    """Read-only provider adapter scoped to exactly one Google account."""

    def list_runtimes(self, account_id: str) -> Sequence[RuntimeSummary]: ...

    def list_runtime_specs(self, account_id: str) -> Sequence[RuntimeSpecSummary]: ...


class RuntimeLifecycleProvider(RuntimeInventoryProvider, Protocol):
    """Colab runtime operations; create requests require stable idempotency IDs."""

    def get_runtime(self, account_id: str, runtime_name: str) -> RuntimeSummary: ...

    def create_runtime(
        self,
        account_id: str,
        runtime_spec: dict,
        *,
        request_id: str,
        timeout_seconds: float = 360.0,
        poll_interval_seconds: float = 2.0,
    ) -> RuntimeSummary: ...

    def delete_runtime(self, account_id: str, runtime_name: str) -> None: ...
