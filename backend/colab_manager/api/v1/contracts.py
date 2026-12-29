"""Strict, versioned Pydantic contracts for the public REST API."""

from __future__ import annotations

from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, UUID4

from colab_manager.observability.telemetry import SpanRecord, MetricRecord, CheckpointRecord
from colab_manager.core.contracts import (
    AccountSummary,
    ExecutionMode,
    ExecutionState,
    ExecutionRequest,
    ExecutionSummary,
    ProjectSummary,
    RuntimeSummary,
    RuntimeSpecSummary,
    FileEntrySummary,
    FileKind,
)
from colab_manager.core.errors import ErrorCode


API_VERSION = "v1"
DataT = TypeVar("DataT")


class RequestModel(BaseModel):
    """Strict input model: unknown fields are rejected."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
    )


class ResponseModel(BaseModel):
    """Forward-tolerant output model: additive server fields are ignored."""

    model_config = ConfigDict(
        extra="ignore",
        frozen=True,
        str_strip_whitespace=True,
    )


class ApiErrorResponse(ResponseModel):
    request_id: str = Field(min_length=1, max_length=128)
    code: ErrorCode
    message: str = Field(min_length=1, max_length=512)
    retryable: bool = False


class ApiResponse(ResponseModel, Generic[DataT]):
    request_id: str = Field(min_length=1, max_length=128)
    data: DataT


class PageRequest(RequestModel):
    page_size: int = Field(default=50, ge=1, le=100)
    cursor: str | None = Field(default=None, max_length=512)


class PageResponse(ResponseModel, Generic[DataT]):
    items: list[DataT]
    next_cursor: str | None = Field(default=None, max_length=512)


class AccountResponse(ResponseModel):
    account_id: str = Field(min_length=1, max_length=128)
    email: str = Field(min_length=1, max_length=320)
    display_name: str | None = Field(default=None, max_length=256)

    @classmethod
    def from_domain(cls, account: AccountSummary) -> "AccountResponse":
        return cls(
            account_id=account.account_id,
            email=account.email,
            display_name=account.display_name,
        )


class ProjectResponse(ResponseModel):
    project_id: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=256)
    root_uri: str = Field(min_length=1, max_length=2048)
    account_id: str | None = Field(default=None, max_length=128)

    @classmethod
    def from_domain(cls, project: ProjectSummary) -> "ProjectResponse":
        return cls(
            project_id=project.project_id,
            name=project.name,
            root_uri=project.root_uri,
            account_id=project.account_id,
        )


class SpanIngestRequest(RequestModel):
    account_id: str = Field(min_length=1, max_length=128)
    trace_id: str = Field(min_length=1, max_length=128)
    span_id: str = Field(min_length=1, max_length=128)
    parent_span_id: str | None = Field(default=None, max_length=128)
    source_id: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=128)
    status: Literal["ok", "error", "cancelled", "unknown"]
    started_at: str = Field(min_length=1, max_length=64)
    ended_at: str = Field(min_length=1, max_length=64)
    attributes: dict[str, object] = Field(default_factory=dict)


class MetricIngestRequest(RequestModel):
    account_id: str = Field(min_length=1, max_length=128)
    source_id: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=128)
    metric_type: Literal["counter", "gauge", "histogram"]
    value: float
    unit: str = Field(min_length=1, max_length=64)
    observed_at: str = Field(min_length=1, max_length=64)
    dimensions: dict[str, object] = Field(default_factory=dict)


class CheckpointIngestRequest(RequestModel):
    account_id: str = Field(min_length=1, max_length=128)
    source_id: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=128)
    state: str = Field(min_length=1, max_length=64)
    progress: float = Field(ge=0, le=1)
    payload: dict[str, object] = Field(default_factory=dict)


class SpanTelemetryResponse(ResponseModel):
    span_record_id: str
    account_id: str | None
    trace_id: str
    span_id: str
    parent_span_id: str | None
    source_id: str
    name: str
    status: str
    started_at: str
    ended_at: str
    attributes: dict[str, object]
    created_at: str

    @classmethod
    def from_domain(cls, record: SpanRecord) -> "SpanTelemetryResponse":
        return cls(
            span_record_id=record.span_record_id, account_id=record.account_id,
            trace_id=record.trace_id, span_id=record.span_id, parent_span_id=record.parent_span_id,
            source_id=record.source_id, name=record.name, status=record.status,
            started_at=record.started_at, ended_at=record.ended_at,
            attributes=dict(record.attributes), created_at=record.created_at,
        )


class MetricTelemetryResponse(ResponseModel):
    metric_id: str
    account_id: str | None
    source_id: str
    name: str
    metric_type: str
    value: float
    unit: str
    observed_at: str
    dimensions: dict[str, object]
    created_at: str

    @classmethod
    def from_domain(cls, record: MetricRecord) -> "MetricTelemetryResponse":
        return cls(
            metric_id=record.metric_id, account_id=record.account_id,
            source_id=record.source_id, name=record.name, metric_type=record.metric_type,
            value=record.value, unit=record.unit, observed_at=record.observed_at,
            dimensions=dict(record.dimensions), created_at=record.created_at,
        )


class CheckpointTelemetryResponse(ResponseModel):
    checkpoint_id: str
    execution_id: str
    account_id: str
    source_id: str
    name: str
    state: str
    progress: float
    payload: dict[str, object]
    created_at: str

    @classmethod
    def from_domain(cls, record: CheckpointRecord) -> "CheckpointTelemetryResponse":
        return cls(
            checkpoint_id=record.checkpoint_id, execution_id=record.execution_id,
            account_id=record.account_id, source_id=record.source_id, name=record.name,
            state=record.state, progress=record.progress, payload=dict(record.payload),
            created_at=record.created_at,
        )


class RuntimeSpecResponse(ResponseModel):
    variant: str = Field(min_length=1, max_length=64)
    accelerator: str = Field(min_length=1, max_length=64)
    shape: str = Field(min_length=1, max_length=64)
    eligible: bool

    @classmethod
    def from_domain(cls, spec: RuntimeSpecSummary) -> "RuntimeSpecResponse":
        return cls(
            variant=spec.variant,
            accelerator=spec.accelerator,
            shape=spec.shape,
            eligible=spec.eligible,
        )


class RuntimeResponse(ResponseModel):
    runtime_id: str = Field(min_length=1, max_length=512)
    account_id: str = Field(min_length=1, max_length=128)
    state: str = Field(min_length=1, max_length=64)
    display_name: str | None = Field(default=None, max_length=256)

    @classmethod
    def from_domain(cls, runtime: RuntimeSummary) -> "RuntimeResponse":
        return cls(
            runtime_id=runtime.runtime_id,
            account_id=runtime.account_id,
            state=runtime.state,
            display_name=runtime.display_name,
        )


class AccountLinkRequest(RequestModel):
    identity_token: str = Field(min_length=1, max_length=16384)


class RuntimeSpecRequest(RequestModel):
    variant: Literal["VARIANT_CPU", "VARIANT_GPU", "VARIANT_TPU"]
    accelerator: str = Field(min_length=1, max_length=64)
    shape: Literal["SHAPE_STANDARD", "SHAPE_HIGHMEM"]


class RuntimeCreateRequest(RequestModel):
    account_id: str = Field(min_length=1, max_length=128)
    runtime_spec: RuntimeSpecRequest
    request_id: UUID4


class StorageEntryResponse(ResponseModel):
    path: str = Field(min_length=1, max_length=2048)
    name: str = Field(min_length=1, max_length=512)
    kind: FileKind
    size_bytes: int = Field(ge=0)
    modified_at: str = Field(default="", max_length=64)

    @classmethod
    def from_domain(cls, entry: FileEntrySummary) -> "StorageEntryResponse":
        return cls(
            path=entry.path,
            name=entry.name,
            kind=entry.kind,
            size_bytes=entry.size_bytes,
            modified_at=entry.modified_at,
        )


class DirectoryCreateRequest(RequestModel):
    path: str = Field(min_length=1, max_length=2048)


class ExecutionCreateRequest(RequestModel):
    account_id: str = Field(min_length=1, max_length=128)
    project_id: str = Field(min_length=1, max_length=128)
    source_uri: str = Field(min_length=1, max_length=2048)
    mode: ExecutionMode
    runtime_id: str | None = Field(default=None, max_length=512)
    idempotency_key: str | None = Field(default=None, max_length=128)

    def to_domain(self) -> ExecutionRequest:
        return ExecutionRequest(
            account_id=self.account_id,
            project_id=self.project_id,
            source_uri=self.source_uri,
            mode=self.mode,
            runtime_id=self.runtime_id,
            idempotency_key=self.idempotency_key,
        )


class ExecutionReconciliationRequest(RequestModel):
    outcome: Literal["succeeded", "failed", "cancelled"]
    evidence: str = Field(min_length=8, max_length=2048)


class ExecutionResponse(ResponseModel):
    execution_id: str = Field(min_length=1, max_length=128)
    account_id: str = Field(min_length=1, max_length=128)
    project_id: str = Field(min_length=1, max_length=128)
    state: ExecutionState
    created_at: str = Field(min_length=1, max_length=64)
    updated_at: str = Field(min_length=1, max_length=64)
    runtime_id: str | None = Field(default=None, max_length=512)

    @classmethod
    def from_domain(cls, execution: ExecutionSummary) -> "ExecutionResponse":
        return cls(
            execution_id=execution.execution_id,
            account_id=execution.account_id,
            project_id=execution.project_id,
            state=execution.state,
            created_at=execution.created_at,
            updated_at=execution.updated_at,
            runtime_id=execution.runtime_id,
        )
