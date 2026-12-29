"""SQLite repository for account-owned Colab runtime inventory."""

from __future__ import annotations

from typing import Sequence

from colab_manager.core.contracts import RuntimeSummary
from colab_manager.storage.database import SqliteDatabase


class RuntimeRepository:
    """Persists non-secret runtime metadata; provider credentials stay elsewhere."""

    def __init__(self, database: SqliteDatabase) -> None:
        self._database = database

    def replace_for_account(self, account_id: str, runtimes: Sequence[RuntimeSummary]) -> None:
        if any(runtime.account_id != account_id for runtime in runtimes):
            raise ValueError("Runtime snapshot contains a different account owner.")
        with self._database.transaction() as connection:
            connection.execute("DELETE FROM runtimes WHERE account_id = ?", (account_id,))
            for runtime in runtimes:
                connection.execute(
                    """INSERT INTO runtimes(runtime_id,account_id,state,display_name,updated_at)
                    VALUES (?,?,?,?,CURRENT_TIMESTAMP)
                    ON CONFLICT(account_id,runtime_id) DO UPDATE SET
                    state=excluded.state, display_name=excluded.display_name,
                    updated_at=CURRENT_TIMESTAMP""",
                    (runtime.runtime_id, runtime.account_id, runtime.state, runtime.display_name),
                )

    def upsert(self, runtime: RuntimeSummary) -> None:
        with self._database.transaction() as connection:
            connection.execute(
                """INSERT INTO runtimes(runtime_id,account_id,state,display_name,updated_at)
                VALUES (?,?,?,?,CURRENT_TIMESTAMP)
                ON CONFLICT(account_id,runtime_id) DO UPDATE SET
                state=excluded.state, display_name=excluded.display_name,
                updated_at=CURRENT_TIMESTAMP""",
                (runtime.runtime_id, runtime.account_id, runtime.state, runtime.display_name),
            )

    def delete(self, account_id: str, runtime_id: str) -> bool:
        with self._database.transaction() as connection:
            changed = connection.execute(
                "DELETE FROM runtimes WHERE account_id=? AND runtime_id=?",
                (account_id, runtime_id),
            ).rowcount
        return changed == 1

    def get(self, account_id: str, runtime_id: str) -> RuntimeSummary | None:
        with self._database.connection() as connection:
            row = connection.execute(
                """SELECT runtime_id,account_id,state,display_name FROM runtimes
                WHERE account_id=? AND runtime_id=?""",
                (account_id, runtime_id),
            ).fetchone()
        if row is None:
            return None
        return RuntimeSummary(row["runtime_id"], row["account_id"], row["state"], row["display_name"])

    def list_for_account(self, account_id: str) -> Sequence[RuntimeSummary]:
        with self._database.connection() as connection:
            rows = connection.execute(
                """SELECT runtime_id,account_id,state,display_name FROM runtimes
                WHERE account_id=? ORDER BY COALESCE(display_name,runtime_id),runtime_id""",
                (account_id,),
            ).fetchall()
        return tuple(
            RuntimeSummary(row["runtime_id"], row["account_id"], row["state"], row["display_name"])
            for row in rows
        )
