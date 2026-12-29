"""Authorization and local service tests for SEC-03 enforcement."""

from __future__ import annotations

import unittest

from colab_manager.core.contracts import (
    AccountSummary,
    ExecutionMode,
    ExecutionRequest,
    ExecutionState,
    ProjectSummary,
    RuntimeSummary,
)
from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.security.principal import Principal
from colab_manager.services.local import (
    LocalAccountService,
    LocalExecutionService,
    LocalProjectService,
)
from colab_manager.storage.database import SqliteDatabase
from colab_manager.storage.repositories import (
    AccountRepository,
    ExecutionRepository,
    ProjectRepository,
)
from colab_manager.storage.runtime_repository import RuntimeRepository


class AuthorizedServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.database = SqliteDatabase(":memory:")
        self.database.initialize()
        self.accounts = AccountRepository(self.database)
        self.projects = ProjectRepository(self.database)
        self.executions = ExecutionRepository(self.database)
        self.runtimes = RuntimeRepository(self.database)
        self.accounts.save(AccountSummary("account-1", "one@example.test"))
        self.accounts.save(AccountSummary("account-2", "two@example.test"))
        self.projects.save(ProjectSummary("project-1", "Project One", "project://one", "account-1"))
        self.projects.save(ProjectSummary("project-2", "Project Two", "project://two", "account-2"))
        self.principal = Principal(
            "user-1",
            frozenset({"account-1"}),
            frozenset({
                "accounts:read", "projects:read", "executions:create",
                "executions:read", "executions:cancel",
            }),
        )
        self.account_service = LocalAccountService(self.accounts)
        self.project_service = LocalProjectService(self.projects)
        self.execution_service = LocalExecutionService(self.executions, self.projects, runtimes=self.runtimes)

    def tearDown(self) -> None:
        self.database.close()

    def request(self, *, account_id: str = "account-1", project_id: str = "project-1", key: str = "intent-1") -> ExecutionRequest:
        return ExecutionRequest(
            account_id=account_id,
            project_id=project_id,
            source_uri="project://main.py",
            mode=ExecutionMode.LOCAL,
            idempotency_key=key,
        )

    def test_account_list_is_limited_to_principal_ownership(self) -> None:
        self.assertEqual(
            self.account_service.list_accounts(self.principal),
            (AccountSummary("account-1", "one@example.test"),),
        )

    def test_account_access_requires_scope_and_ownership(self) -> None:
        no_scope = Principal("user-1", frozenset({"account-1"}), frozenset())
        with self.assertRaises(BackendError) as missing_scope:
            self.account_service.list_accounts(no_scope)
        self.assertEqual(missing_scope.exception.code, ErrorCode.PERMISSION_DENIED)
        with self.assertRaises(BackendError):
            self.account_service.get_account(self.principal, "account-2")

    def test_project_list_requires_account_ownership(self) -> None:
        projects = self.project_service.list_projects(self.principal, "account-1")
        self.assertEqual(tuple(project.project_id for project in projects), ("project-1",))
        with self.assertRaises(BackendError):
            self.project_service.list_projects(self.principal, "account-2")

    def test_execution_submission_requires_idempotency_key(self) -> None:
        request = ExecutionRequest(
            account_id="account-1",
            project_id="project-1",
            source_uri="project://main.py",
            mode=ExecutionMode.LOCAL,
        )
        with self.assertRaises(BackendError) as raised:
            self.execution_service.submit(self.principal, request)
        self.assertEqual(raised.exception.code, ErrorCode.INVALID_ARGUMENT)

    def test_idempotent_submission_persists_worker_payload(self) -> None:
        first = self.execution_service.submit(self.principal, self.request())
        retry = self.execution_service.submit(self.principal, self.request())
        self.assertEqual(first.execution_id, retry.execution_id)
        self.assertEqual(first.state, ExecutionState.QUEUED)
        self.assertEqual(first.source_uri, "project://main.py")
        self.assertEqual(first.mode, ExecutionMode.LOCAL)
        self.assertEqual(self.executions.find_by_idempotency_key("account-1", "intent-1"), first)

    def test_colab_submission_requires_an_active_runtime_owned_by_the_account(self):
        request = ExecutionRequest(
            account_id="account-1",
            project_id="project-1",
            source_uri="project://main.py",
            mode=ExecutionMode.COLAB,
            idempotency_key="colab-intent",
        )
        with self.assertRaises(BackendError) as missing_id:
            self.execution_service.submit(self.principal, request)
        self.assertEqual(missing_id.exception.code, ErrorCode.INVALID_ARGUMENT)

        with self.assertRaises(BackendError) as missing_runtime:
            self.execution_service.submit(
                self.principal,
                ExecutionRequest(
                    account_id="account-1", project_id="project-1",
                    source_uri="project://main.py", mode=ExecutionMode.COLAB,
                    runtime_id="r1", idempotency_key="colab-intent",
                ),
            )
        self.assertEqual(missing_runtime.exception.code, ErrorCode.NOT_FOUND)

        self.runtimes.upsert(RuntimeSummary("r1", "account-1", "ACTIVE"))
        submitted = self.execution_service.submit(
            self.principal,
            ExecutionRequest(
                account_id="account-1", project_id="project-1",
                source_uri="project://main.py", mode=ExecutionMode.COLAB,
                runtime_id="r1", idempotency_key="colab-intent",
            ),
        )
        self.assertEqual(submitted.runtime_id, "r1")
        self.assertEqual(submitted.mode, ExecutionMode.COLAB)

    def test_reusing_idempotency_key_for_different_request_is_conflict(self) -> None:
        self.execution_service.submit(self.principal, self.request())
        changed = ExecutionRequest(
            account_id="account-1",
            project_id="project-1",
            source_uri="project://different.py",
            mode=ExecutionMode.LOCAL,
            idempotency_key="intent-1",
        )
        with self.assertRaises(BackendError) as raised:
            self.execution_service.submit(self.principal, changed)
        self.assertEqual(raised.exception.code, ErrorCode.CONFLICT)

    def test_cross_account_project_submission_is_denied(self) -> None:
        with self.assertRaises(BackendError) as raised:
            self.execution_service.submit(self.principal, self.request(project_id="project-2"))
        self.assertEqual(raised.exception.code, ErrorCode.PERMISSION_DENIED)

    def test_execution_read_and_cancel_enforce_scope_and_owner(self) -> None:
        execution = self.execution_service.submit(self.principal, self.request())
        self.assertEqual(self.execution_service.get_execution(self.principal, execution.execution_id), execution)
        cancelled = self.execution_service.cancel(self.principal, execution.execution_id)
        self.assertEqual(cancelled.state, ExecutionState.CANCELLED)
        with self.assertRaises(BackendError) as repeated:
            self.execution_service.cancel(self.principal, execution.execution_id)
        self.assertEqual(repeated.exception.code, ErrorCode.CONFLICT)

    def test_unknown_execution_requires_authorized_manual_reconciliation(self):
        submitted = self.execution_service.submit(self.principal, self.request())
        claim = self.executions.claim_next("crashed-worker")
        self.executions.mark_claim_unknown(submitted.execution_id, claim.claim_token)
        reconciled = self.execution_service.reconcile_unknown(
            self.principal,
            submitted.execution_id,
            ExecutionState.FAILED,
            "Confirmed failure from runtime logs.",
        )
        self.assertEqual(reconciled.state, ExecutionState.FAILED)
        with self.assertRaises(BackendError) as repeated:
            self.execution_service.reconcile_unknown(
                self.principal, submitted.execution_id, ExecutionState.SUCCEEDED,
                "Conflicting later decision.",
            )
        self.assertEqual(repeated.exception.code, ErrorCode.CONFLICT)

    def test_interactive_stdin_requires_scope_account_and_running_state(self):
        class FakeInputBroker:
            def __init__(self):
                self.inputs = []
            def submit_input(self, execution_id, value):
                self.inputs.append((execution_id, value))
            def cancel_execution(self, execution_id):
                pass

        broker = FakeInputBroker()
        service = LocalExecutionService(
            self.executions, self.projects, runtimes=self.runtimes, input_broker=broker
        )
        submitted = service.submit(self.principal, self.request())
        self.executions.claim_next("worker-stdin")
        result = service.provide_input(self.principal, submitted.execution_id, "hello")
        self.assertEqual(result.state, ExecutionState.RUNNING)
        self.assertEqual(broker.inputs, [(submitted.execution_id, "hello")])

    def test_running_execution_cancellation_is_authorized_and_fenced(self):
        execution = self.execution_service.submit(self.principal, self.request())
        claim = self.executions.claim_next("worker-1")
        self.assertEqual(claim.execution.execution_id, execution.execution_id)
        self.execution_service.set_running_canceller(
            lambda execution_id: self.executions.request_cancel(execution_id, claim.claim_token) is not None
        )
        cancelling = self.execution_service.cancel(self.principal, execution.execution_id)
        self.assertEqual(cancelling.state, ExecutionState.CANCELLING)
        completed = self.executions.finish_claim(
            execution.execution_id, claim.claim_token, ExecutionState.CANCELLED
        )
        self.assertEqual(completed.state, ExecutionState.CANCELLED)

    def test_foreign_principal_cannot_read_or_cancel_execution(self) -> None:
        execution = self.execution_service.submit(self.principal, self.request())
        other = Principal(
            "user-2",
            frozenset({"account-2"}),
            frozenset({"executions:read", "executions:cancel"}),
        )
        with self.assertRaises(BackendError):
            self.execution_service.get_execution(other, execution.execution_id)
        with self.assertRaises(BackendError):
            self.execution_service.cancel(other, execution.execution_id)


if __name__ == "__main__":
    unittest.main()
