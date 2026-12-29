"""Parameterized SQLite repositories for non-secret domain metadata."""

from __future__ import annotations

import sqlite3
from typing import Sequence

from colab_manager.core.contracts import (
    AccountSummary,
    ExecutionState,
    ExecutionSummary,
    ProjectSummary,
)
from colab_manager.storage.database import SqliteDatabase


class AccountRepository:
    def __init__(self, database: SqliteDatabase) -> None:
        self._database = database

    def save(self, account: AccountSummary) -> None:
        with self._database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO accounts(account_id, email, display_name)
                VALUES (?, ?, ?)
                ON CONFLICT(account_id) DO UPDATE SET
                    email = excluded.email,
                    display_name = excluded.display_name,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (account.account_id, account.email, account.display_name),
            )

    def get(self, account_id: str) -> AccountSummary | None:
        with self._database.connection() as connection:
            row = connection.execute(
                "SELECT account_id, email, display_name FROM accounts WHERE account_id = ?",
                (account_id,),
            ).fetchone()
        if row is None:
            return None
        return AccountSummary(row["account_id"], row["email"], row["display_name"])

    def list_all(self) -> Sequence[AccountSummary]:
        with self._database.connection() as connection:
            rows = connection.execute(
                "SELECT account_id, email, display_name FROM accounts ORDER BY email"
            ).fetchall()
        return tuple(AccountSummary(row["account_id"], row["email"], row["display_name"]) for row in rows)


class ProjectRepository:
    def __init__(self, database: SqliteDatabase) -> None:
        self._database = database

    def save(self, project: ProjectSummary) -> None:
        with self._database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO projects(project_id, name, root_uri, account_id)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(project_id) DO UPDATE SET
                    name = excluded.name,
                    root_uri = excluded.root_uri,
                    account_id = excluded.account_id,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (project.project_id, project.name, project.root_uri, project.account_id),
            )

    def get(self, project_id: str) -> ProjectSummary | None:
        with self._database.connection() as connection:
            row = connection.execute(
                "SELECT project_id, name, root_uri, account_id FROM projects WHERE project_id = ?",
                (project_id,),
            ).fetchone()
        if row is None:
            return None
        return ProjectSummary(row["project_id"], row["name"], row["root_uri"], row["account_id"])

    def list_all(self, account_id: str | None = None) -> Sequence[ProjectSummary]:
        with self._database.connection() as connection:
            if account_id is None:
                rows = connection.execute(
                    "SELECT project_id, name, root_uri, account_id FROM projects ORDER BY name"
                ).fetchall()
            else:
                rows = connection.execute(
                    """
                    SELECT project_id, name, root_uri, account_id
                    FROM projects WHERE account_id = ? ORDER BY name
                    """,
                    (account_id,),
                ).fetchall()
        return tuple(
            ProjectSummary(row["project_id"], row["name"], row["root_uri"], row["account_id"])
            for row in rows
        )


class ExecutionRepository:
    def __init__(self, database: SqliteDatabase) -> None:
        self._database = database

    def save(self, execution: ExecutionSummary) -> None:
        with self._database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO executions(
                    execution_id, account_id, project_id, runtime_id, state, created_at, updated_at, idempotency_key, request_fingerprint
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(execution_id) DO UPDATE SET
                    account_id = excluded.account_id,
                    project_id = excluded.project_id,
                    runtime_id = excluded.runtime_id,
                    state = excluded.state,
                    updated_at = excluded.updated_at,
                    idempotency_key = excluded.idempotency_key,
                    request_fingerprint = excluded.request_fingerprint
                """,
                (
                    execution.execution_id,
                    execution.account_id,
                    execution.project_id,
                    execution.runtime_id,
                    execution.state.value,
                    execution.created_at,
                    execution.updated_at,
                    execution.idempotency_key,
                    execution.request_fingerprint,
                ),
            )

    def get(self, execution_id: str) -> ExecutionSummary | None:
        with self._database.connection() as connection:
            row = connection.execute(
                """
                SELECT execution_id, account_id, project_id, runtime_id, state, created_at, updated_at, idempotency_key, request_fingerprint
                FROM executions WHERE execution_id = ?
                """,
                (execution_id,),
            ).fetchone()
        if row is None:
            return None
        try:
            state = ExecutionState(row["state"])
        except ValueError as exc:
            raise RuntimeError("Stored execution state is invalid.") from exc
        return ExecutionSummary(
            execution_id=row["execution_id"],
            account_id=row["account_id"],
            project_id=row["project_id"],
            runtime_id=row["runtime_id"],
            state=state,
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            idempotency_key=row["idempotency_key"],
            request_fingerprint=row["request_fingerprint"],
        )


    def find_by_idempotency_key(
        self, account_id: str, idempotency_key: str
    ) -> ExecutionSummary | None:
        with self._database.connection() as connection:
            row = connection.execute(
                """
                SELECT execution_id, account_id, project_id, runtime_id, state,
                       created_at, updated_at, idempotency_key, request_fingerprint
                FROM executions
                WHERE account_id = ? AND idempotency_key = ?
                """,
                (account_id, idempotency_key),
            ).fetchone()
        if row is None:
            return None
        try:
            state = ExecutionState(row["state"])
        except ValueError as exc:
            raise RuntimeError("Stored execution state is invalid.") from exc
        return ExecutionSummary(
            execution_id=row["execution_id"],
            account_id=row["account_id"],
            project_id=row["project_id"],
            runtime_id=row["runtime_id"],
            state=state,
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            idempotency_key=row["idempotency_key"],
            request_fingerprint=row["request_fingerprint"],
        )
