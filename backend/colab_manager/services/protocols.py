"""Platform-neutral service interfaces.

Protocols deliberately contain no Flutter, FastAPI, database, Google SDK, or
operating-system imports. Platform adapters implement these contracts while
sharing authorization and business rules in the backend core.
"""

from __future__ import annotations

from typing import Protocol, Sequence

from colab_manager.security.principal import Principal


from colab_manager.core.contracts import (
    AccountSummary,
    ExecutionRequest,
    ExecutionSummary,
    FileEntrySummary,
    ProjectSummary,
    RuntimeSummary,
    RuntimeSpecSummary,
)


class AccountService(Protocol):
    def list_accounts(self, principal: Principal) -> Sequence[AccountSummary]: ...

    def get_account(self, principal: Principal, account_id: str) -> AccountSummary: ...


class ProjectService(Protocol):
    def list_projects(self, principal: Principal, account_id: str) -> Sequence[ProjectSummary]: ...

    def get_project(self, principal: Principal, project_id: str) -> ProjectSummary: ...


class RuntimeService(Protocol):
    def list_runtimes(self, principal: Principal, account_id: str) -> Sequence[RuntimeSummary]: ...

    def list_runtime_specs(self, principal: Principal, account_id: str) -> Sequence[RuntimeSpecSummary]: ...

    def get_runtime(self, principal: Principal, account_id: str, runtime_id: str) -> RuntimeSummary: ...


class ExecutionService(Protocol):
    def submit(self, principal: Principal, request: ExecutionRequest) -> ExecutionSummary: ...

    def get_execution(self, principal: Principal, execution_id: str) -> ExecutionSummary: ...

    def cancel(self, principal: Principal, execution_id: str) -> ExecutionSummary: ...

    def provide_input(self, principal: Principal, execution_id: str, value: str) -> ExecutionSummary: ...

    def reconcile_unknown(self, principal: Principal, execution_id: str, outcome: ExecutionState, evidence: str) -> ExecutionSummary: ...


class RuntimeLifecycleService(Protocol):
    def create_runtime(
        self, principal: Principal, account_id: str, runtime_spec: dict, request_id: str
    ) -> RuntimeSummary: ...

    def delete_runtime(self, principal: Principal, account_id: str, runtime_id: str) -> None: ...


class DriveService(Protocol):
    def list_entries(self, principal: Principal, account_id: str, runtime_id: str, path: str = "content") -> Sequence[FileEntrySummary]: ...

    def read_file(self, principal: Principal, account_id: str, runtime_id: str, path: str) -> bytes: ...

    def write_file(self, principal: Principal, account_id: str, runtime_id: str, path: str, content: bytes) -> FileEntrySummary: ...

    def create_directory(self, principal: Principal, account_id: str, runtime_id: str, path: str) -> None: ...

    def delete_entry(self, principal: Principal, account_id: str, runtime_id: str, path: str) -> None: ...


class AccountLinkService(Protocol):
    def link_account(self, principal: Principal, identity_token: str) -> AccountSummary: ...

    def unlink_account(self, principal: Principal, account_id: str) -> None: ...
