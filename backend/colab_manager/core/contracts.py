"""Small immutable data contracts shared across backend service boundaries."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class ExecutionMode(str, Enum):
    LOCAL = "local"
    COLAB = "colab"


class ExecutionState(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLING = "cancelling"
    CANCELLED = "cancelled"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class AccountSummary:
    account_id: str
    email: str
    display_name: str | None = None


@dataclass(frozen=True, slots=True)
class ProjectSummary:
    project_id: str
    name: str
    root_uri: str
    account_id: str | None = None


@dataclass(frozen=True, slots=True)
class RuntimeSpecSummary:
    variant: str
    accelerator: str
    shape: str
    eligible: bool


@dataclass(frozen=True, slots=True)
class RuntimeSummary:
    runtime_id: str
    account_id: str
    state: str
    display_name: str | None = None


@dataclass(frozen=True, slots=True)
class ExecutionRequest:
    account_id: str
    project_id: str
    source_uri: str
    mode: ExecutionMode
    runtime_id: str | None = None
    idempotency_key: str | None = None


@dataclass(frozen=True, slots=True)
class ExecutionSummary:
    execution_id: str
    account_id: str
    project_id: str
    state: ExecutionState
    created_at: str
    updated_at: str
    runtime_id: str | None = None
    idempotency_key: str | None = None
    request_fingerprint: str | None = None
    source_uri: str | None = None
    mode: ExecutionMode | None = None


@dataclass(frozen=True, slots=True)
class ExecutionClaim:
    """Private worker claim; claim tokens must never be returned by public APIs."""

    execution: ExecutionSummary
    worker_id: str
    claim_token: str


@dataclass(frozen=True, slots=True)
class ColabRuntimeConnection:
    """Ephemeral runtime proxy credentials; never persist or include in logs."""

    runtime_name: str
    url: str
    token: str = field(repr=False)
    expires_at: str


class FileKind(str, Enum):
    FILE = "file"
    DIRECTORY = "directory"


@dataclass(frozen=True, slots=True)
class FileEntrySummary:
    path: str
    name: str
    kind: FileKind
    size_bytes: int
    modified_at: str
