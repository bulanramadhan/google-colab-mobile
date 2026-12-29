"""Execution worker writes trace, duration metric, and durable checkpoints."""

from __future__ import annotations

import unittest

from colab_manager.core.contracts import AccountSummary, ExecutionMode, ExecutionState, ExecutionSummary, ProjectSummary
from colab_manager.observability.telemetry import ObservabilityRepository
from colab_manager.services.worker import ExecutionWorker
from colab_manager.storage.database import SqliteDatabase
from colab_manager.storage.repositories import AccountRepository, ExecutionRepository, ProjectRepository


class SuccessfulAdapter:
    def execute(self, execution):
        return None


class ExecutionObservabilityTests(unittest.TestCase):
    def setUp(self):
        self.database = SqliteDatabase(":memory:")
        self.database.initialize()
        AccountRepository(self.database).save(AccountSummary("account-1", "owner@example.test"))
        ProjectRepository(self.database).save(ProjectSummary("project-1", "Demo", "project://demo", "account-1"))
        self.executions = ExecutionRepository(self.database)
        self.executions.save(ExecutionSummary(
            "execution-1", "account-1", "project-1", ExecutionState.QUEUED,
            "2026-12-29T00:00:00Z", "2026-12-29T00:00:00Z",
            idempotency_key="intent-1", request_fingerprint="fingerprint",
            source_uri="project://main.py", mode=ExecutionMode.COLAB,
        ))
        self.telemetry = ObservabilityRepository(self.database)

    def tearDown(self):
        self.database.close()

    def test_worker_records_claim_and_terminal_checkpoints_span_and_duration(self):
        worker = ExecutionWorker(
            self.executions,
            SuccessfulAdapter(),
            observability=self.telemetry,
        )
        result = worker.run_once("worker-1")
        self.assertEqual(result.state, ExecutionState.SUCCEEDED)
        checkpoints = self.telemetry.list_checkpoints("account-1", "execution-1")
        self.assertEqual([item.name for item in checkpoints], ["claimed", "succeeded"])
        spans = self.telemetry.list_spans("account-1", "execution-1")
        self.assertEqual(len(spans), 1)
        self.assertEqual(spans[0].status, "ok")
        metrics = self.telemetry.list_metrics("account-1", name="execution.duration")
        self.assertEqual(len(metrics), 1)
        self.assertEqual(metrics[0].unit, "ms")


if __name__ == "__main__":
    unittest.main()
