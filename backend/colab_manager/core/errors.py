"""Typed errors shared by platform adapters and service implementations."""

from __future__ import annotations

from enum import Enum
from typing import Mapping


class ErrorCode(str, Enum):
    """Stable machine-readable error categories."""

    INVALID_ARGUMENT = "invalid_argument"
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"
    UNAUTHENTICATED = "unauthenticated"
    PERMISSION_DENIED = "permission_denied"
    UNAVAILABLE = "unavailable"
    DEADLINE_EXCEEDED = "deadline_exceeded"
    RESOURCE_EXHAUSTED = "resource_exhausted"
    FAILED_PRECONDITION = "failed_precondition"
    INTERNAL = "internal"


class BackendError(Exception):
    """Expected service failure with a stable code and safe public message."""

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        retryable: bool = False,
        context: Mapping[str, str] | None = None,
    ) -> None:
        if not message or not message.strip():
            raise ValueError("message must not be empty")
        self.code = code
        self.message = message
        self.retryable = retryable
        self.context = dict(context or {})
        super().__init__(message)

    def __str__(self) -> str:
        return self.message
