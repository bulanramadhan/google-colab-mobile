"""Versioned SQLite schema migrations."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass(frozen=True, slots=True)
class Migration:
    version: int
    statements: tuple[str, ...]


MIGRATIONS = (
    Migration(
        version=1,
        statements=(
            """
            CREATE TABLE accounts (
                account_id TEXT PRIMARY KEY,
                email TEXT NOT NULL,
                display_name TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """,
            """
            CREATE TABLE projects (
                project_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                root_uri TEXT NOT NULL,
                account_id TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (account_id) REFERENCES accounts(account_id) ON DELETE RESTRICT,
                UNIQUE (project_id, account_id)
            )
            """,
            """
            CREATE TABLE executions (
                execution_id TEXT PRIMARY KEY,
                account_id TEXT NOT NULL,
                project_id TEXT NOT NULL,
                runtime_id TEXT,
                state TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (account_id) REFERENCES accounts(account_id) ON DELETE RESTRICT,
                FOREIGN KEY (project_id, account_id) REFERENCES projects(project_id, account_id) ON DELETE RESTRICT
            )
            """,
            "CREATE INDEX idx_projects_account_id ON projects(account_id)",
            "CREATE INDEX idx_executions_project_id ON executions(project_id)",
            "CREATE INDEX idx_executions_account_id ON executions(account_id)",
        ),
    ),
    Migration(
        version=2,
        statements=(
            """
            CREATE TABLE events (
                cursor INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id TEXT NOT NULL UNIQUE,
                timestamp TEXT NOT NULL,
                event_type TEXT NOT NULL,
                severity TEXT NOT NULL,
                source_id TEXT NOT NULL,
                account_id TEXT,
                trace_id TEXT,
                payload_json TEXT NOT NULL
            )
            """,
            "CREATE INDEX idx_events_account_cursor ON events(account_id, cursor)",
        ),
    ),
    Migration(
        version=3,
        statements=(
            "ALTER TABLE executions ADD COLUMN idempotency_key TEXT",
            "CREATE UNIQUE INDEX idx_executions_account_idempotency ON executions(account_id, idempotency_key) WHERE idempotency_key IS NOT NULL",
        ),
    ),
    Migration(
        version=4,
        statements=(
            "ALTER TABLE executions ADD COLUMN request_fingerprint TEXT NOT NULL DEFAULT ''",
        ),
    ),
    Migration(
        version=5,
        statements=(
            """
            CREATE TABLE runtimes (
                runtime_id TEXT NOT NULL,
                account_id TEXT NOT NULL,
                state TEXT NOT NULL,
                display_name TEXT,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (account_id, runtime_id),
                FOREIGN KEY (account_id) REFERENCES accounts(account_id) ON DELETE RESTRICT
            )
            """,
            "CREATE INDEX idx_runtimes_account_state ON runtimes(account_id, state)",
        ),
    ),
    Migration(
        version=6,
        statements=(
            "ALTER TABLE executions ADD COLUMN source_uri TEXT",
            "ALTER TABLE executions ADD COLUMN mode TEXT",
            "CREATE INDEX idx_executions_state_created ON executions(state, created_at)",
        ),
    ),
)


def apply_migrations(connection: sqlite3.Connection) -> None:
    """Apply each unapplied migration atomically and reject unknown future schemas."""
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            applied_at TEXT NOT NULL
        )
        """
    )
    row = connection.execute(
        "SELECT COALESCE(MAX(version), 0) AS version FROM schema_migrations"
    ).fetchone()
    current_version = int(row["version"])
    latest_version = max((migration.version for migration in MIGRATIONS), default=0)
    if current_version > latest_version:
        raise RuntimeError("Database schema is newer than this application supports.")

    for migration in MIGRATIONS:
        if migration.version <= current_version:
            continue
        connection.execute("BEGIN IMMEDIATE")
        try:
            for statement in migration.statements:
                connection.execute(statement)
            applied_at = datetime.now(timezone.utc).isoformat()
            connection.execute(
                "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                (migration.version, applied_at),
            )
            connection.commit()
        except BaseException:
            connection.rollback()
            raise


def current_schema_version(connection: sqlite3.Connection) -> int:
    row = connection.execute(
        "SELECT COALESCE(MAX(version), 0) AS version FROM schema_migrations"
    ).fetchone()
    return int(row["version"])
