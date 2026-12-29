"""Platform-neutral service interfaces.

Protocols deliberately contain no Flutter, FastAPI, database, Google SDK, or
operating-system imports. Platform adapters implement these contracts while
sharing authorization and business rules in the backend core.
"""

from __future__ import annotations

from typing import Protocol, Sequence

from colab_manager.core.contracts import (
    AccountSummary,
    ExecutionRequest,
    ExecutionSummary,
    ProjectSummary,
    RuntimeSummary,
)


class AccountService(Protocol):
    def list_accounts(self) -> Sequence[AccountSummary]: ...

    def get_account(self, account_id: str) -> AccountSummary: ...


class ProjectService(Protocol):
    def list_projects(self, account_id: str | None = None) -> Sequence[ProjectSummary]: ...

    def get_project(self, project_id: str) -> ProjectSummary: ...


class RuntimeService(Protocol):
    def list_runtimes(self, account_id: str) -> Sequence[RuntimeSummary]: ...

    def get_runtime(self, account_id: str, runtime_id: str) -> RuntimeSummary: ...


class ExecutionService(Protocol):
    def submit(self, request: ExecutionRequest) -> ExecutionSummary: ...

    def get_execution(self, execution_id: str) -> ExecutionSummary: ...

    def cancel(self, execution_id: str) -> ExecutionSummary: ...
