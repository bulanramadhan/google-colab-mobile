"""Execution worker tests for safe, non-replaying queue semantics."""

from __future__ import annotations

import unittest
import threading

from colab_manager.core.contracts import (
    AccountSummary, ExecutionMode, ExecutionState, ExecutionSummary, ProjectSummary,
)
from colab_manager.services.worker import ExecutionWorker, ExecutionWorkerLoop, ExecutionCancelled, KnownExecutionFailure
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

    def test_worker_loop_is_lifecycle_managed_and_not_restartable(self):
        import threading
        class IdleWorker:
            def __init__(self):
                self.calls = 0
            def run_once(self, worker_id):
                self.calls += 1
                return None
        worker = IdleWorker()
        loop = ExecutionWorkerLoop(worker, "background", poll_interval_seconds=0.01, join_timeout_seconds=1)
        loop.start()
        threading.Event().wait(0.04)
        self.assertTrue(loop.running)
        loop.stop()
        self.assertFalse(loop.running)
        self.assertGreaterEqual(worker.calls, 1)
        with self.assertRaises(RuntimeError):
            loop.start()

    def test_running_execution_can_be_cancelled_and_fenced(self):
        class BlockingAdapter:
            def __init__(self):
                self.started = threading.Event()
                self.release = threading.Event()
                self.cancelled = False
            def execute(self, execution):
                self.started.set()
                self.release.wait(2)
                if self.cancelled:
                    raise ExecutionCancelled()
            def cancel(self, execution_id):
                self.cancelled = True
                self.release.set()
                return True

        adapter = BlockingAdapter()
        worker = ExecutionWorker(self.repo, adapter)
        result = []
        thread = threading.Thread(target=lambda: result.append(worker.run_once("worker")))
        thread.start()
        self.assertTrue(adapter.started.wait(1))
        self.assertTrue(worker.cancel_running("e"))
        thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertEqual(result[0].state, ExecutionState.CANCELLED)
        self.assertIsNone(worker.run_once("worker"))

    def test_orphaned_running_claims_become_unknown_and_are_not_requeued(self):
        self.assertIsNotNone(self.repo.claim_next("crashed-worker"))
        worker = ExecutionWorker(self.repo, FakeAdapter())
        self.assertEqual(worker.reconcile_orphaned_claims(), 1)
        self.assertEqual(self.repo.get("e").state, ExecutionState.UNKNOWN)
        self.assertIsNone(worker.run_once("restarted-worker"))

    def test_ambiguous_transport_failure_is_unknown_and_not_replayed(self) -> None:
        adapter = FakeAdapter(TimeoutError("response lost"))
        worker = ExecutionWorker(self.repo, adapter)
        result = worker.run_once("worker")
        self.assertEqual(result.state, ExecutionState.UNKNOWN)
        self.assertIsNone(worker.run_once("worker"))
        self.assertEqual(adapter.calls, 1)


if __name__ == "__main__":
    unittest.main()
