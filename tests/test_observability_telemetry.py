"""Durable trace, metric, checkpoint, and authorization tests."""

from __future__ import annotations

import unittest

from colab_manager.core.contracts import AccountSummary, ExecutionMode, ExecutionState, ExecutionSummary, ProjectSummary
from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.observability.telemetry import (
    CheckpointInput, MetricInput, ObservabilityRepository, SpanInput,
)
from colab_manager.security.principal import Principal
from colab_manager.services.observability import ObservabilityService
from colab_manager.storage.database import SqliteDatabase
from colab_manager.storage.repositories import AccountRepository, ExecutionRepository, ProjectRepository


class ObservabilityTelemetryTests(unittest.TestCase):
    def setUp(self):
        self.database = SqliteDatabase(":memory:")
        self.database.initialize()
        self.accounts = AccountRepository(self.database)
        self.projects = ProjectRepository(self.database)
        self.executions = ExecutionRepository(self.database)
        self.accounts.save(AccountSummary("account-1", "owner@example.test"))
        self.projects.save(ProjectSummary("project-1", "Demo", "project://demo", "account-1"))
        self.executions.save(ExecutionSummary(
            "execution-1", "account-1", "project-1", ExecutionState.RUNNING,
            "2026-12-29T00:00:00Z", "2026-12-29T00:00:01Z",
            source_uri="project://main.py", mode=ExecutionMode.COLAB, runtime_id="runtime-1",
        ))
        self.repository = ObservabilityRepository(self.database)
        self.service = ObservabilityService(self.repository, self.executions)
        self.owner = Principal(
            "owner-1",
            frozenset({"account-1"}),
            frozenset({"observability:write", "observability:read"}),
        )

    def tearDown(self):
        self.database.close()

    def test_span_and_metric_round_trip_with_redaction(self):
        span = self.repository.record_span(SpanInput(
            account_id="account-1", trace_id="trace-1", span_id="span-1",
            parent_span_id=None, source_id="android", name="runtime.connect",
            status="ok", started_at="2026-12-29T00:00:00Z",
            ended_at="2026-12-29T00:00:01Z",
            attributes={"runtime_id": "runtime-1", "access_token": "do-not-store"},
        ))
        self.assertEqual(span.span_id, "span-1")
        self.assertNotEqual(span.attributes["access_token"], "do-not-store")
        self.assertEqual(self.repository.list_spans("account-1", "trace-1")[0].name, "runtime.connect")

        metric = self.repository.record_metric(MetricInput(
            account_id="account-1", source_id="colab", name="runtime.cpu",
            metric_type="gauge", value=0.75, unit="ratio",
            observed_at="2026-12-29T00:00:01Z", dimensions={"runtime_id": "runtime-1"},
        ))
        self.assertEqual(self.repository.list_metrics("account-1", name="runtime.cpu")[0].value, 0.75)
        self.assertEqual(metric.metric_type, "gauge")

    def test_checkpoint_round_trip_is_execution_scoped(self):
        checkpoint = self.repository.record_checkpoint(CheckpointInput(
            execution_id="execution-1", account_id="account-1", source_id="worker",
            name="kernel-started", state="running", progress=0.25,
            payload={"kernel_id": "kernel-1"},
        ))
        self.assertEqual(checkpoint.progress, 0.25)
        records = self.repository.list_checkpoints("account-1", "execution-1")
        self.assertEqual(records[0].name, "kernel-started")

    def test_service_enforces_account_scope_and_execution_ownership(self):
        span = SpanInput(
            account_id="account-1", trace_id="trace-2", span_id="span-2",
            parent_span_id=None, source_id="desktop", name="backend.request",
            status="ok", started_at="2026-12-29T00:00:00Z",
            ended_at="2026-12-29T00:00:01Z", attributes={},
        )
        self.assertEqual(self.service.record_span(self.owner, span).trace_id, "trace-2")
        with self.assertRaises(BackendError) as denied:
            self.service.record_span(
                self.owner,
                SpanInput(
                    account_id="account-2", trace_id="trace-3", span_id="span-3",
                    parent_span_id=None, source_id="web", name="unauthorized",
                    status="ok", started_at="2026-12-29T00:00:00Z",
                    ended_at="2026-12-29T00:00:01Z", attributes={},
                ),
            )
        self.assertEqual(denied.exception.code, ErrorCode.PERMISSION_DENIED)

        with self.assertRaises(BackendError) as mismatch:
            self.service.record_checkpoint(self.owner, CheckpointInput(
                execution_id="execution-1", account_id="account-2", source_id="worker",
                name="wrong-owner", state="running", progress=0.5, payload={},
            ))
        self.assertEqual(mismatch.exception.code, ErrorCode.PERMISSION_DENIED)

    def test_non_finite_metrics_and_invalid_progress_are_rejected(self):
        with self.assertRaises(BackendError):
            self.repository.record_metric(MetricInput(
                account_id="account-1", source_id="test", name="bad",
                metric_type="gauge", value=float("nan"), unit="count",
                observed_at="2026-12-29T00:00:00Z", dimensions={},
            ))
        with self.assertRaises(BackendError):
            self.repository.record_checkpoint(CheckpointInput(
                execution_id="execution-1", account_id="account-1", source_id="worker",
                name="bad-progress", state="running", progress=1.5, payload={},
            ))


if __name__ == "__main__":
    unittest.main()
