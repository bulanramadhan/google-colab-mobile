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
    Migration(1, (
        """CREATE TABLE accounts (
            account_id TEXT PRIMARY KEY, email TEXT NOT NULL, display_name TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""",
        """CREATE TABLE projects (
            project_id TEXT PRIMARY KEY, name TEXT NOT NULL, root_uri TEXT NOT NULL,
            account_id TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (account_id) REFERENCES accounts(account_id) ON DELETE RESTRICT,
            UNIQUE (project_id, account_id)
        )""",
        """CREATE TABLE executions (
            execution_id TEXT PRIMARY KEY, account_id TEXT NOT NULL, project_id TEXT NOT NULL,
            runtime_id TEXT, state TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            FOREIGN KEY (account_id) REFERENCES accounts(account_id) ON DELETE RESTRICT,
            FOREIGN KEY (project_id, account_id) REFERENCES projects(project_id, account_id) ON DELETE RESTRICT
        )""",
        "CREATE INDEX idx_projects_account_id ON projects(account_id)",
        "CREATE INDEX idx_executions_project_id ON executions(project_id)",
        "CREATE INDEX idx_executions_account_id ON executions(account_id)",
    )),
    Migration(2, (
        """CREATE TABLE events (
            cursor INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT NOT NULL UNIQUE,
            timestamp TEXT NOT NULL, event_type TEXT NOT NULL, severity TEXT NOT NULL,
            source_id TEXT NOT NULL, account_id TEXT, trace_id TEXT, payload_json TEXT NOT NULL
        )""",
        "CREATE INDEX idx_events_account_cursor ON events(account_id, cursor)",
    )),
    Migration(3, (
        "ALTER TABLE executions ADD COLUMN idempotency_key TEXT",
        "CREATE UNIQUE INDEX idx_executions_account_idempotency ON executions(account_id, idempotency_key) WHERE idempotency_key IS NOT NULL",
    )),
    Migration(4, ("ALTER TABLE executions ADD COLUMN request_fingerprint TEXT NOT NULL DEFAULT ''",)),
    Migration(5, (
        """CREATE TABLE runtimes (
            runtime_id TEXT NOT NULL, account_id TEXT NOT NULL, state TEXT NOT NULL,
            display_name TEXT, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (account_id, runtime_id),
            FOREIGN KEY (account_id) REFERENCES accounts(account_id) ON DELETE RESTRICT
        )""",
        "CREATE INDEX idx_runtimes_account_state ON runtimes(account_id, state)",
    )),
    Migration(6, (
        "ALTER TABLE executions ADD COLUMN source_uri TEXT",
        "ALTER TABLE executions ADD COLUMN mode TEXT",
        "CREATE INDEX idx_executions_state_created ON executions(state, created_at)",
    )),
    Migration(7, (
        "ALTER TABLE executions ADD COLUMN worker_id TEXT",
        "ALTER TABLE executions ADD COLUMN claim_nonce TEXT",
        "ALTER TABLE executions ADD COLUMN claimed_at TEXT",
        "CREATE INDEX idx_executions_claimed ON executions(state, claimed_at)",
    )),
    Migration(8, (
        """CREATE TABLE account_links (
            actor_id TEXT NOT NULL,
            account_id TEXT NOT NULL,
            linked_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (actor_id, account_id),
            FOREIGN KEY (account_id) REFERENCES accounts(account_id) ON DELETE RESTRICT
        )""",
        "CREATE INDEX idx_account_links_actor ON account_links(actor_id, linked_at)",
        "CREATE UNIQUE INDEX idx_account_links_account_unique ON account_links(account_id)",
    )),
    Migration(9, (
        """CREATE TABLE execution_reconciliations (
            execution_id TEXT PRIMARY KEY,
            account_id TEXT NOT NULL,
            reconciled_by TEXT NOT NULL,
            outcome TEXT NOT NULL CHECK (outcome IN ('succeeded', 'failed', 'cancelled')),
            evidence TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (execution_id) REFERENCES executions(execution_id) ON DELETE CASCADE,
            FOREIGN KEY (account_id) REFERENCES accounts(account_id) ON DELETE RESTRICT
        )""",
        "CREATE INDEX idx_execution_reconciliations_account ON execution_reconciliations(account_id, created_at)",
    )),
    Migration(10, (
        """CREATE TABLE telemetry_spans (
            span_record_id TEXT PRIMARY KEY,
            account_id TEXT,
            trace_id TEXT NOT NULL,
            span_id TEXT NOT NULL,
            parent_span_id TEXT,
            source_id TEXT NOT NULL,
            name TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('ok', 'error', 'cancelled', 'unknown')),
            started_at TEXT NOT NULL,
            ended_at TEXT NOT NULL,
            attributes_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE (trace_id, span_id),
            FOREIGN KEY (account_id) REFERENCES accounts(account_id) ON DELETE CASCADE
        )""",
        "CREATE INDEX idx_telemetry_spans_account_trace ON telemetry_spans(account_id, trace_id, started_at)",
        """CREATE TABLE telemetry_metrics (
            metric_id TEXT PRIMARY KEY,
            account_id TEXT,
            source_id TEXT NOT NULL,
            name TEXT NOT NULL,
            metric_type TEXT NOT NULL CHECK (metric_type IN ('counter', 'gauge', 'histogram')),
            value REAL NOT NULL,
            unit TEXT NOT NULL,
            observed_at TEXT NOT NULL,
            dimensions_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (account_id) REFERENCES accounts(account_id) ON DELETE CASCADE
        )""",
        "CREATE INDEX idx_telemetry_metrics_account_name ON telemetry_metrics(account_id, name, observed_at)",
        """CREATE TABLE execution_checkpoints (
            checkpoint_id TEXT PRIMARY KEY,
            execution_id TEXT NOT NULL,
            account_id TEXT NOT NULL,
            source_id TEXT NOT NULL,
            name TEXT NOT NULL,
            state TEXT NOT NULL,
            progress REAL NOT NULL CHECK (progress >= 0 AND progress <= 1),
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (execution_id) REFERENCES executions(execution_id) ON DELETE CASCADE,
            FOREIGN KEY (account_id) REFERENCES accounts(account_id) ON DELETE RESTRICT
        )""",
        "CREATE INDEX idx_execution_checkpoints_execution ON execution_checkpoints(execution_id, created_at)",
    )),
)


def apply_migrations(connection: sqlite3.Connection) -> None:
    """Apply each unapplied migration atomically and reject unknown future schemas."""
    connection.execute(
        """CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL
        )"""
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
            connection.execute(
                "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                (migration.version, datetime.now(timezone.utc).isoformat()),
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
