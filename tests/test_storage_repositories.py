"""SQLite migration and repository tests using isolated in-memory databases."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from colab_manager.core.contracts import (
    AccountSummary,
    ExecutionMode,
    ExecutionState,
    ExecutionSummary,
    ProjectSummary,
)
from colab_manager.storage.database import DatabaseNotInitializedError, SqliteDatabase
from colab_manager.storage.migrations import current_schema_version
from colab_manager.storage.repositories import (
    AccountRepository,
    ExecutionRepository,
    ProjectRepository,
)


class StorageRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.database = SqliteDatabase(":memory:")
        self.accounts = AccountRepository(self.database)
        self.projects = ProjectRepository(self.database)
        self.executions = ExecutionRepository(self.database)

    def tearDown(self) -> None:
        self.database.close()

    def test_database_requires_initialization(self) -> None:
        with self.assertRaises(DatabaseNotInitializedError):
            self.accounts.list_all()

    def test_migrations_apply_once_and_set_foreign_keys(self) -> None:
        self.database.initialize()
        with self.database.connection() as connection:
            self.assertEqual(current_schema_version(connection), 6)
            self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        self.database.initialize()
        with self.database.connection() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0], 6)

    def test_account_and_project_round_trip(self) -> None:
        self.database.initialize()
        account = AccountSummary("account-1", "owner@example.test", "Owner")
        project = ProjectSummary("project-1", "Demo", "project://project-1", "account-1")
        self.accounts.save(account)
        self.projects.save(project)
        self.assertEqual(self.accounts.get("account-1"), account)
        self.assertEqual(self.projects.get("project-1"), project)
        self.assertEqual(self.projects.list_all("account-1"), (project,))

    def test_execution_round_trip_and_state_update(self) -> None:
        self.database.initialize()
        self.accounts.save(AccountSummary("account-1", "owner@example.test"))
        self.projects.save(ProjectSummary("project-1", "Demo", "project://project-1", "account-1"))
        execution = ExecutionSummary(
            execution_id="execution-1",
            account_id="account-1",
            project_id="project-1",
            runtime_id="runtime-1",
            state=ExecutionState.QUEUED,
            created_at="2026-12-29T00:00:00Z",
            updated_at="2026-12-29T00:00:00Z",
            idempotency_key="intent-1",
            request_fingerprint="fingerprint-1",
            source_uri="project://main.py",
            mode=ExecutionMode.COLAB,
        )
        self.executions.save(execution)
        self.assertEqual(self.executions.get("execution-1"), execution)
        updated = ExecutionSummary(
            execution_id=execution.execution_id,
            account_id=execution.account_id,
            project_id=execution.project_id,
            runtime_id=execution.runtime_id,
            state=ExecutionState.RUNNING,
            created_at=execution.created_at,
            updated_at="2026-12-29T00:01:00Z",
            idempotency_key=execution.idempotency_key,
            request_fingerprint=execution.request_fingerprint,
            source_uri=execution.source_uri,
            mode=execution.mode,
        )
        self.executions.save(updated)
        self.assertEqual(self.executions.get("execution-1"), updated)
        self.assertEqual(
            self.executions.find_by_idempotency_key("account-1", "intent-1"),
            updated,
        )

    def test_foreign_keys_reject_unowned_account_or_project(self) -> None:
        self.database.initialize()
        with self.assertRaises(sqlite3.IntegrityError):
            self.projects.save(ProjectSummary("project-1", "Demo", "project://p", "missing-account"))

    def test_execution_rejects_account_project_mismatch(self) -> None:
        self.database.initialize()
        self.accounts.save(AccountSummary("account-1", "one@example.test"))
        self.accounts.save(AccountSummary("account-2", "two@example.test"))
        self.projects.save(ProjectSummary("project-1", "Demo", "project://p", "account-1"))
        execution = ExecutionSummary(
            execution_id="execution-cross-account",
            account_id="account-2",
            project_id="project-1",
            state=ExecutionState.QUEUED,
            created_at="2026-12-29T00:00:00Z",
            updated_at="2026-12-29T00:00:00Z",
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.executions.save(execution)

    def test_schema_contains_no_credential_columns(self) -> None:
        self.database.initialize()
        with self.database.connection() as connection:
            for table in ("accounts", "projects", "executions", "runtimes"):
                columns = {
                    row["name"].lower()
                    for row in connection.execute(f"PRAGMA table_info({table})").fetchall()
                }
                self.assertFalse(
                    any(
                        marker in column
                        for column in columns
                        for marker in ("token", "secret", "password", "credential")
                    )
                )

    def test_file_database_persists_after_reopen(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state" / "manager.sqlite3"
            first = SqliteDatabase(path)
            first.initialize()
            AccountRepository(first).save(AccountSummary("account-1", "owner@example.test"))
            first.close()

            second = SqliteDatabase(path)
            second.initialize()
            self.assertEqual(
                AccountRepository(second).get("account-1"),
                AccountSummary("account-1", "owner@example.test"),
            )
            second.close()

    def test_transaction_rolls_back_on_failure(self) -> None:
        self.database.initialize()
        with self.assertRaises(sqlite3.IntegrityError):
            with self.database.transaction() as connection:
                connection.execute(
                    "INSERT INTO projects(project_id, name, root_uri, account_id) VALUES (?, ?, ?, ?)",
                    ("project-1", "Demo", "project://p", "missing-account"),
                )
        with self.database.connection() as connection:
            count = connection.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        self.assertEqual(count, 0)


if __name__ == "__main__":
    unittest.main()
