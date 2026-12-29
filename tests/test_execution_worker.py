"""Execution worker tests for safe, non-replaying queue semantics."""

from __future__ import annotations

import unittest

from colab_manager.core.contracts import (
    AccountSummary, ExecutionMode, ExecutionState, ExecutionSummary, ProjectSummary,
)
from colab_manager.services.worker import ExecutionWorker, KnownExecutionFailure
from colab_manager.observability.events import SqliteEventJournal
from colab_manager.storage.database import SqliteDatabase
from colab_manager.storage.repositories import AccountRepository, ExecutionRepository, ProjectRepository


class FakeAdapter:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls = 0

    def execute(self, execution: ExecutionSummary) -> None:
        self.calls += 1
        if self.error:
            raise self.error


class ExecutionWorkerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = SqliteDatabase(":memory:")
        self.db.initialize()
        AccountRepository(self.db).save(AccountSummary("a", "a@example.test"))
        ProjectRepository(self.db).save(ProjectSummary("p", "P", "project://p", "a"))
        self.repo = ExecutionRepository(self.db)
        self.repo.save(ExecutionSummary(
            execution_id="e", account_id="a", project_id="p", state=ExecutionState.QUEUED,
            created_at="now", updated_at="now", source_uri="project://main.py",
            mode=ExecutionMode.COLAB,
        ))

    def tearDown(self) -> None:
        self.db.close()

    def test_successful_execution_finishes_once(self) -> None:
        adapter = FakeAdapter()
        result = ExecutionWorker(self.repo, adapter).run_once("worker")
        self.assertEqual(result.state, ExecutionState.SUCCEEDED)
        self.assertEqual(adapter.calls, 1)
        self.assertIsNone(ExecutionWorker(self.repo, adapter).run_once("worker"))
        self.assertEqual(adapter.calls, 1)

    def test_proven_failure_is_failed(self) -> None:
        adapter = FakeAdapter(KnownExecutionFailure("rejected before execution"))
        result = ExecutionWorker(self.repo, adapter).run_once("worker")
        self.assertEqual(result.state, ExecutionState.FAILED)

    def test_worker_writes_lifecycle_events_with_trace_correlation(self):
        adapter = FakeAdapter()
        journal = SqliteEventJournal(self.db)
        result = ExecutionWorker(self.repo, adapter, event_journal=journal).run_once("worker")
        events = journal.read_after(0, account_ids=("a",))
        self.assertEqual(result.state, ExecutionState.SUCCEEDED)
        self.assertEqual([event.event_type for event in events], ["execution.claimed", "execution.succeeded"])
        self.assertTrue(all(event.trace_id == "e" for event in events))
        self.assertEqual(events[0].payload["execution_id"], "e")

    def test_ambiguous_transport_failure_is_unknown_and_not_replayed(self) -> None:
        adapter = FakeAdapter(TimeoutError("response lost"))
        worker = ExecutionWorker(self.repo, adapter)
        result = worker.run_once("worker")
        self.assertEqual(result.state, ExecutionState.UNKNOWN)
        self.assertIsNone(worker.run_once("worker"))
        self.assertEqual(adapter.calls, 1)


if __name__ == "__main__":
    unittest.main()
