"""SQLite migration, repository, and worker-claim tests."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from colab_manager.core.contracts import (
    AccountSummary, ExecutionMode, ExecutionState, ExecutionSummary, ProjectSummary,
)
from colab_manager.storage.database import DatabaseNotInitializedError, SqliteDatabase
from colab_manager.storage.migrations import current_schema_version
from colab_manager.storage.repositories import AccountRepository, AccountLinkRepository, ExecutionRepository, ProjectRepository


class StorageRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.database = SqliteDatabase(":memory:")
        self.accounts = AccountRepository(self.database)
        self.projects = ProjectRepository(self.database)
        self.executions = ExecutionRepository(self.database)

    def tearDown(self) -> None:
        self.database.close()

    def _seed(self) -> None:
        self.database.initialize()
        self.accounts.save(AccountSummary("account-1", "owner@example.test"))
        self.projects.save(ProjectSummary("project-1", "Demo", "project://project-1", "account-1"))

    def _execution(self, execution_id: str = "execution-1") -> ExecutionSummary:
        return ExecutionSummary(
            execution_id=execution_id, account_id="account-1", project_id="project-1",
            runtime_id="runtime-1", state=ExecutionState.QUEUED,
            created_at="2026-12-29T00:00:00Z", updated_at="2026-12-29T00:00:00Z",
            idempotency_key=f"intent-{execution_id}", request_fingerprint="fingerprint",
            source_uri="project://main.py", mode=ExecutionMode.COLAB,
        )

    def test_database_requires_initialization(self) -> None:
        with self.assertRaises(DatabaseNotInitializedError):
            self.accounts.list_all()

    def test_migrations_apply_once_and_set_foreign_keys(self) -> None:
        self._seed()
        with self.database.connection() as connection:
            self.assertEqual(current_schema_version(connection), 10)
            self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        self.database.initialize()
        with self.database.connection() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0], 10)

    def test_unknown_execution_reconciliation_is_audited_and_never_requeued(self):
        self._seed()
        execution = self._execution()
        execution = ExecutionSummary(
            execution.execution_id, execution.account_id, execution.project_id,
            ExecutionState.UNKNOWN, execution.created_at, execution.updated_at,
            runtime_id=execution.runtime_id, idempotency_key=execution.idempotency_key,
            request_fingerprint=execution.request_fingerprint,
            source_uri=execution.source_uri, mode=execution.mode,
        )
        self.executions.save(execution)
        reconciled = self.executions.reconcile_unknown(
            execution.execution_id,
            ExecutionState.SUCCEEDED,
            "operator-1",
            "Confirmed completed in Colab runtime history.",
        )
        self.assertEqual(reconciled.state, ExecutionState.SUCCEEDED)
        self.assertIsNone(self.executions.claim_next("worker-after-reconcile"))
        with self.database.connection() as connection:
            audit = connection.execute(
                "SELECT reconciled_by, outcome, evidence FROM execution_reconciliations WHERE execution_id=?",
                (execution.execution_id,),
            ).fetchone()
        self.assertEqual(audit["reconciled_by"], "operator-1")
        self.assertEqual(audit["outcome"], "succeeded")
        self.assertIn("Colab runtime history", audit["evidence"])

    def test_account_and_project_round_trip(self) -> None:
        self._seed()
        account = AccountSummary("account-1", "owner@example.test")
        project = ProjectSummary("project-1", "Demo", "project://project-1", "account-1")
        self.assertEqual(self.accounts.get("account-1"), account)
        self.assertEqual(self.projects.get("project-1"), project)
        self.assertEqual(self.projects.list_all("account-1"), (project,))

    def test_execution_request_metadata_round_trip(self) -> None:
        self._seed()
        execution = self._execution()
        self.executions.save(execution)
        self.assertEqual(self.executions.get(execution.execution_id), execution)
        self.assertEqual(self.executions.find_by_idempotency_key("account-1", execution.idempotency_key), execution)

    def test_worker_claim_is_single_use_and_completion_is_fenced(self) -> None:
        self._seed()
        self.executions.save(self._execution())
        claim = self.executions.claim_next("worker-a")
        self.assertIsNotNone(claim)
        self.assertEqual(claim.execution.state, ExecutionState.RUNNING)
        self.assertEqual(claim.execution.source_uri, "project://main.py")
        self.assertIsNone(self.executions.claim_next("worker-b"))
        self.assertIsNone(self.executions.finish_claim("execution-1", "stale-token", ExecutionState.SUCCEEDED))
        finished = self.executions.finish_claim("execution-1", claim.claim_token, ExecutionState.SUCCEEDED)
        self.assertEqual(finished.state, ExecutionState.SUCCEEDED)
        self.assertIsNone(self.executions.finish_claim("execution-1", claim.claim_token, ExecutionState.FAILED))

    def test_interrupted_claim_becomes_unknown_not_requeued(self) -> None:
        self._seed()
        self.executions.save(self._execution())
        claim = self.executions.claim_next("worker-a")
        unknown = self.executions.mark_claim_unknown("execution-1", claim.claim_token)
        self.assertEqual(unknown.state, ExecutionState.UNKNOWN)
        self.assertIsNone(self.executions.claim_next("worker-b"))

    def test_account_links_support_multi_account_identity_and_idempotent_unlink(self):
        self._seed()
        self.accounts.save(AccountSummary("account-2", "second@example.test"))
        links = AccountLinkRepository(self.database)
        self.assertTrue(links.link("actor-1", "account-1"))
        self.assertTrue(links.link("actor-1", "account-2"))
        self.assertFalse(links.link("actor-1", "account-2"))
        self.assertEqual(links.list_account_ids("actor-1"), ("account-1", "account-2"))
        self.assertTrue(links.is_linked("actor-1", "account-1"))
        self.assertTrue(links.unlink("actor-1", "account-1"))
        self.assertFalse(links.unlink("actor-1", "account-1"))
        self.assertEqual(links.list_account_ids("actor-1"), ("account-2",))

    def test_account_link_atomically_persists_metadata_and_prevents_second_owner(self):
        self.database.initialize()
        links = AccountLinkRepository(self.database)
        first = AccountSummary("google-subject", "first@example.test", "First")
        self.assertTrue(links.link_account("actor-1", first))
        self.assertEqual(self.accounts.get("google-subject"), first)
        changed = AccountSummary("google-subject", "attacker@example.test", "Attacker")
        with self.assertRaises(sqlite3.IntegrityError):
            links.link_account("actor-2", changed)
        self.assertEqual(self.accounts.get("google-subject"), first)
        self.assertEqual(links.list_account_ids("actor-1"), ("google-subject",))
        self.assertEqual(links.list_account_ids("actor-2"), ())

    def test_account_link_requires_existing_account(self):
        self.database.initialize()
        with self.assertRaises(sqlite3.IntegrityError):
            AccountLinkRepository(self.database).link("actor-1", "missing-account")

    def test_foreign_keys_reject_unowned_account_or_project(self) -> None:
        self.database.initialize()
        with self.assertRaises(sqlite3.IntegrityError):
            self.projects.save(ProjectSummary("project-1", "Demo", "project://p", "missing-account"))

    def test_execution_rejects_account_project_mismatch(self) -> None:
        self.database.initialize()
        self.accounts.save(AccountSummary("account-1", "one@example.test"))
        self.accounts.save(AccountSummary("account-2", "two@example.test"))
        self.projects.save(ProjectSummary("project-1", "Demo", "project://p", "account-1"))
        bad = ExecutionSummary(
            execution_id="cross", account_id="account-2", project_id="project-1",
            state=ExecutionState.QUEUED, created_at="now", updated_at="now",
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.executions.save(bad)

    def test_schema_contains_no_credential_columns(self) -> None:
        self._seed()
        with self.database.connection() as connection:
            for table in ("accounts", "projects", "executions", "runtimes", "account_links"):
                columns = {row["name"].lower() for row in connection.execute(f"PRAGMA table_info({table})")}
                self.assertFalse(any(marker in col for col in columns for marker in ("token", "secret", "password", "credential")))

    def test_file_database_persists_after_reopen(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state" / "manager.sqlite3"
            first = SqliteDatabase(path)
            first.initialize()
            AccountRepository(first).save(AccountSummary("account-1", "owner@example.test"))
            first.close()
            second = SqliteDatabase(path)
            second.initialize()
            self.assertEqual(AccountRepository(second).get("account-1"), AccountSummary("account-1", "owner@example.test"))
            second.close()

    def test_transaction_rolls_back_on_failure(self) -> None:
        self.database.initialize()
        with self.assertRaises(sqlite3.IntegrityError):
            with self.database.transaction() as connection:
                connection.execute(
                    "INSERT INTO projects(project_id,name,root_uri,account_id) VALUES (?,?,?,?)",
                    ("project-1", "Demo", "project://p", "missing-account"),
                )
        with self.database.connection() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM projects").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
