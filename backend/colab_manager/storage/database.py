"""SQLite connection lifecycle and transaction boundary."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from threading import RLock
from typing import Iterator

from colab_manager.storage.migrations import apply_migrations


class DatabaseNotInitializedError(RuntimeError):
    """Raised when a database operation occurs before initialize()."""


class SqliteDatabase:
    """Single-connection SQLite adapter with serialized, explicit transactions."""

    def __init__(self, path: str | Path, *, timeout: float = 5.0) -> None:
        self.path = ":memory:" if str(path) == ":memory:" else str(Path(path).expanduser())
        self.timeout = timeout
        self._connection: sqlite3.Connection | None = None
        self._lock = RLock()

    @property
    def initialized(self) -> bool:
        return self._connection is not None

    def initialize(self) -> None:
        with self._lock:
            if self._connection is not None:
                return
            if self.path != ":memory:":
                Path(self.path).expanduser().parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(
                self.path,
                timeout=self.timeout,
                check_same_thread=False,
                isolation_level=None,
            )
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            if self.path != ":memory:":
                connection.execute("PRAGMA journal_mode = WAL")
            try:
                apply_migrations(connection)
            except Exception:
                connection.close()
                raise
            self._connection = connection

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            connection = self._require_connection()
            yield connection

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            connection = self._require_connection()
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
                connection.commit()
            except BaseException:
                connection.rollback()
                raise

    def close(self) -> None:
        with self._lock:
            if self._connection is not None:
                self._connection.close()
                self._connection = None

    def _require_connection(self) -> sqlite3.Connection:
        if self._connection is None:
            raise DatabaseNotInitializedError("Database must be initialized before use.")
        return self._connection
