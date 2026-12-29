"""Provider boundary for retrieving Colab runtime inventory."""

from __future__ import annotations

from typing import Protocol, Sequence

from colab_manager.core.contracts import RuntimeSummary


class RuntimeInventoryProvider(Protocol):
    """Read-only provider adapter; implementations must scope requests to one account."""

    def list_runtimes(self, account_id: str) -> Sequence[RuntimeSummary]: ...
