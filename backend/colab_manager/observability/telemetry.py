"""Durable, bounded trace, metric, and execution-checkpoint storage."""

from __future__ import annotations

import json
import math
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Mapping

from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.observability.events import EventRedactor
from colab_manager.storage.database import SqliteDatabase


@dataclass(frozen=True, slots=True)
class SpanInput:
    account_id: str | None
    trace_id: str
    span_id: str
    parent_span_id: str | None
    source_id: str
    name: str
    status: str
    started_at: str
    ended_at: str
    attributes: Mapping[str, object]


@dataclass(frozen=True, slots=True)
class SpanRecord(SpanInput):
    span_record_id: str
    created_at: str


@dataclass(frozen=True, slots=True)
class MetricInput:
    account_id: str | None
    source_id: str
    name: str
    metric_type: str
    value: float
    unit: str
    observed_at: str
    dimensions: Mapping[str, object]


@dataclass(frozen=True, slots=True)
class MetricRecord(MetricInput):
    metric_id: str
    created_at: str


@dataclass(frozen=True, slots=True)
class CheckpointInput:
    execution_id: str
    account_id: str
    source_id: str
    name: str
    state: str
    progress: float
    payload: Mapping[str, object]


@dataclass(frozen=True, slots=True)
class CheckpointRecord(CheckpointInput):
    checkpoint_id: str
    created_at: str


class ObservabilityRepository:
    """Stores structured telemetry after redaction and strict payload bounds."""

    SPAN_STATUSES = frozenset({"ok", "error", "cancelled", "unknown"})
    METRIC_TYPES = frozenset({"counter", "gauge", "histogram"})

    def __init__(self, database: SqliteDatabase) -> None:
        self._database = database

    @staticmethod
    def _required(value: str, field: str, limit: int = 128) -> str:
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, f"{field} is invalid.")
        return value.strip()

    def record_span(self, span: SpanInput) -> SpanRecord:
        trace_id = self._required(span.trace_id, "trace_id")
        span_id = self._required(span.span_id, "span_id")
        source_id = self._required(span.source_id, "source_id")
        name = self._required(span.name, "span name")
        if span.status not in self.SPAN_STATUSES:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Span status is invalid.")
        started_at = self._required(span.started_at, "started_at", 64)
        ended_at = self._required(span.ended_at, "ended_at", 64)
        attributes = EventRedactor.redact(span.attributes)
        attributes_json = json.dumps(attributes, ensure_ascii=False, separators=(",", ":"))
        record_id = str(uuid.uuid4())
        created_at = datetime.now(timezone.utc).isoformat()
        try:
            with self._database.transaction() as connection:
                connection.execute(
                    """INSERT INTO telemetry_spans(
                        span_record_id, account_id, trace_id, span_id, parent_span_id,
                        source_id, name, status, started_at, ended_at, attributes_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        record_id, span.account_id, trace_id, span_id, span.parent_span_id,
                        source_id, name, span.status, started_at, ended_at, attributes_json, created_at,
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise BackendError(ErrorCode.CONFLICT, "Span ID already exists in this trace or account is invalid.") from exc
        return SpanRecord(
            account_id=span.account_id, trace_id=trace_id, span_id=span_id,
            parent_span_id=span.parent_span_id, source_id=source_id, name=name,
            status=span.status, started_at=started_at, ended_at=ended_at,
            attributes=attributes, span_record_id=record_id, created_at=created_at,
        )

    def record_metric(self, metric: MetricInput) -> MetricRecord:
        source_id = self._required(metric.source_id, "source_id")
        name = self._required(metric.name, "metric name")
        unit = self._required(metric.unit, "metric unit", 64)
        observed_at = self._required(metric.observed_at, "observed_at", 64)
        if (
            metric.metric_type not in self.METRIC_TYPES
            or not isinstance(metric.value, (int, float))
            or isinstance(metric.value, bool)
            or not math.isfinite(metric.value)
        ):
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Metric type or value is invalid.")
        dimensions = EventRedactor.redact(metric.dimensions)
        dimensions_json = json.dumps(dimensions, ensure_ascii=False, separators=(",", ":"))
        metric_id = str(uuid.uuid4())
        created_at = datetime.now(timezone.utc).isoformat()
        try:
            with self._database.transaction() as connection:
                connection.execute(
                    """INSERT INTO telemetry_metrics(
                        metric_id, account_id, source_id, name, metric_type, value,
                        unit, observed_at, dimensions_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        metric_id, metric.account_id, source_id, name, metric.metric_type,
                        float(metric.value), unit, observed_at, dimensions_json, created_at,
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Metric account is invalid.") from exc
        return MetricRecord(
            account_id=metric.account_id, source_id=source_id, name=name,
            metric_type=metric.metric_type, value=float(metric.value), unit=unit,
            observed_at=observed_at, dimensions=dimensions,
            metric_id=metric_id, created_at=created_at,
        )

    def record_checkpoint(self, checkpoint: CheckpointInput) -> CheckpointRecord:
        execution_id = self._required(checkpoint.execution_id, "execution_id")
        account_id = self._required(checkpoint.account_id, "account_id")
        source_id = self._required(checkpoint.source_id, "source_id")
        name = self._required(checkpoint.name, "checkpoint name")
        state = self._required(checkpoint.state, "checkpoint state")
        if (
            not isinstance(checkpoint.progress, (int, float))
            or isinstance(checkpoint.progress, bool)
            or not math.isfinite(checkpoint.progress)
            or not 0 <= checkpoint.progress <= 1
        ):
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Checkpoint progress must be between 0 and 1.")
        payload = EventRedactor.redact(checkpoint.payload)
        payload_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        checkpoint_id = str(uuid.uuid4())
        created_at = datetime.now(timezone.utc).isoformat()
        try:
            with self._database.transaction() as connection:
                connection.execute(
                    """INSERT INTO execution_checkpoints(
                        checkpoint_id, execution_id, account_id, source_id, name,
                        state, progress, payload_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        checkpoint_id, execution_id, account_id, source_id, name,
                        state, float(checkpoint.progress), payload_json, created_at,
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise BackendError(ErrorCode.NOT_FOUND, "Execution or account for checkpoint was not found.") from exc
        return CheckpointRecord(
            execution_id=execution_id, account_id=account_id, source_id=source_id,
            name=name, state=state, progress=float(checkpoint.progress), payload=payload,
            checkpoint_id=checkpoint_id, created_at=created_at,
        )

    def list_spans(self, account_id: str, trace_id: str, *, limit: int = 100) -> tuple[SpanRecord, ...]:
        if not 1 <= limit <= 500:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Telemetry page limit is invalid.")
        with self._database.connection() as connection:
            rows = connection.execute(
                """SELECT * FROM telemetry_spans WHERE account_id=? AND trace_id=?
                ORDER BY started_at ASC LIMIT ?""",
                (account_id, trace_id, limit),
            ).fetchall()
        return tuple(SpanRecord(
            account_id=row["account_id"], trace_id=row["trace_id"], span_id=row["span_id"],
            parent_span_id=row["parent_span_id"], source_id=row["source_id"], name=row["name"],
            status=row["status"], started_at=row["started_at"], ended_at=row["ended_at"],
            attributes=json.loads(row["attributes_json"]), span_record_id=row["span_record_id"],
            created_at=row["created_at"],
        ) for row in rows)

    def list_metrics(self, account_id: str, *, name: str | None = None, limit: int = 500) -> tuple[MetricRecord, ...]:
        if not 1 <= limit <= 1000:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Telemetry page limit is invalid.")
        with self._database.connection() as connection:
            if name:
                rows = connection.execute(
                    """SELECT * FROM telemetry_metrics WHERE account_id=? AND name=?
                    ORDER BY observed_at DESC LIMIT ?""",
                    (account_id, name, limit),
                ).fetchall()
            else:
                rows = connection.execute(
                    """SELECT * FROM telemetry_metrics WHERE account_id=?
                    ORDER BY observed_at DESC LIMIT ?""",
                    (account_id, limit),
                ).fetchall()
        return tuple(MetricRecord(
            account_id=row["account_id"], source_id=row["source_id"], name=row["name"],
            metric_type=row["metric_type"], value=float(row["value"]), unit=row["unit"],
            observed_at=row["observed_at"], dimensions=json.loads(row["dimensions_json"]),
            metric_id=row["metric_id"], created_at=row["created_at"],
        ) for row in rows)

    def list_checkpoints(self, account_id: str, execution_id: str, *, limit: int = 100) -> tuple[CheckpointRecord, ...]:
        if not 1 <= limit <= 500:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Telemetry page limit is invalid.")
        with self._database.connection() as connection:
            rows = connection.execute(
                """SELECT * FROM execution_checkpoints
                WHERE account_id=? AND execution_id=?
                ORDER BY created_at ASC LIMIT ?""",
                (account_id, execution_id, limit),
            ).fetchall()
        return tuple(CheckpointRecord(
            execution_id=row["execution_id"], account_id=row["account_id"],
            source_id=row["source_id"], name=row["name"], state=row["state"],
            progress=float(row["progress"]), payload=json.loads(row["payload_json"]),
            checkpoint_id=row["checkpoint_id"], created_at=row["created_at"],
        ) for row in rows)
