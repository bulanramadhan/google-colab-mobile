"""Structured event records, secret redaction, and durable SQLite journal."""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Mapping, Protocol, Sequence

from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.storage.database import SqliteDatabase


class EventSeverity(str, Enum):
    DEBUG = "debug"
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


@dataclass(frozen=True, slots=True)
class EventInput:
    event_type: str
    severity: EventSeverity
    source_id: str
    payload: Mapping[str, object]
    account_id: str | None = None
    trace_id: str | None = None


@dataclass(frozen=True, slots=True)
class EventRecord:
    cursor: int
    event_id: str
    timestamp: str
    event_type: str
    severity: EventSeverity
    source_id: str
    account_id: str | None
    trace_id: str | None
    payload: Mapping[str, object]


class EventJournal(Protocol):
    def append(self, event: EventInput) -> EventRecord: ...

    def read_after(
        self,
        cursor: int,
        *,
        limit: int = 100,
        account_ids: Sequence[str] = (),
    ) -> Sequence[EventRecord]: ...


class EventRedactor:
    """Redacts credential-shaped fields before events are persisted or streamed."""

    _SENSITIVE_MARKERS = (
        "access_token",
        "refresh_token",
        "id_token",
        "token",
        "secret",
        "password",
        "authorization",
        "cookie",
        "credential",
        "private_key",
        "api_key",
        "client_key",
    )
    _BEARER_PATTERN = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+")
    _ASSIGNMENT_PATTERN = re.compile(
        r"(?i)\b(access_token|refresh_token|api_key|client_secret|password)\s*[:=]\s*[^\s&,;]+"
    )

    @classmethod
    def redact(cls, payload: Mapping[str, object], *, max_bytes: int = 16 * 1024) -> dict[str, object]:
        redacted = cls._redact_value(payload, depth=0)
        if not isinstance(redacted, dict):
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Event payload must be an object.")
        try:
            encoded = json.dumps(redacted, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Event payload must contain JSON values.") from exc
        if len(encoded) > max_bytes:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Event payload exceeds the journal limit.")
        return redacted

    @classmethod
    def _redact_value(cls, value: object, *, depth: int) -> object:
        if depth > 8:
            return "[TRUNCATED]"
        if isinstance(value, Mapping):
            result: dict[str, object] = {}
            for index, (key, item) in enumerate(value.items()):
                if index >= 100:
                    result["_truncated"] = True
                    break
                safe_key = str(key)[:128]
                normalized = safe_key.lower().replace("-", "_")
                if any(marker in normalized for marker in cls._SENSITIVE_MARKERS):
                    result[safe_key] = "[REDACTED]"
                else:
                    result[safe_key] = cls._redact_value(item, depth=depth + 1)
            return result
        if isinstance(value, (list, tuple)):
            return [cls._redact_value(item, depth=depth + 1) for item in value[:100]]
        if isinstance(value, str):
            bounded = value[:4096]
            bounded = cls._BEARER_PATTERN.sub("Bearer [REDACTED]", bounded)
            return cls._ASSIGNMENT_PATTERN.sub(lambda match: f"{match.group(1)}=[REDACTED]", bounded)
        if value is None or isinstance(value, (bool, int, float)):
            return value
        raise BackendError(ErrorCode.INVALID_ARGUMENT, "Event payload contains an unsupported value.")


class SqliteEventJournal:
    def __init__(self, database: SqliteDatabase) -> None:
        self._database = database

    def append(self, event: EventInput) -> EventRecord:
        if (not event.event_type.strip() or len(event.event_type) > 128 or not event.source_id.strip() or len(event.source_id) > 128):
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Event type and source ID are required.")
        payload = EventRedactor.redact(event.payload)
        payload_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        event_id = str(uuid.uuid4())
        timestamp = datetime.now(timezone.utc).isoformat()
        with self._database.transaction() as connection:
            result = connection.execute(
                """
                INSERT INTO events(
                    event_id, timestamp, event_type, severity, source_id,
                    account_id, trace_id, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    timestamp,
                    event.event_type,
                    event.severity.value,
                    event.source_id,
                    event.account_id,
                    event.trace_id,
                    payload_json,
                ),
            )
            cursor = int(result.lastrowid)
        return EventRecord(
            cursor=cursor,
            event_id=event_id,
            timestamp=timestamp,
            event_type=event.event_type,
            severity=event.severity,
            source_id=event.source_id,
            account_id=event.account_id,
            trace_id=event.trace_id,
            payload=payload,
        )

    def read_after(
        self,
        cursor: int,
        *,
        limit: int = 100,
        account_ids: Sequence[str] = (),
    ) -> Sequence[EventRecord]:
        if cursor < 0 or not 1 <= limit <= 500:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Event cursor or page limit is invalid.")
        with self._database.connection() as connection:
            if account_ids:
                placeholders = ",".join("?" for _ in account_ids)
                rows = connection.execute(
                    f"""
                    SELECT cursor, event_id, timestamp, event_type, severity,
                           source_id, account_id, trace_id, payload_json
                    FROM events
                    WHERE cursor > ? AND (account_id IS NULL OR account_id IN ({placeholders}))
                    ORDER BY cursor ASC LIMIT ?
                    """,
                    (cursor, *account_ids, limit),
                ).fetchall()
            else:
                rows = connection.execute(
                    """
                    SELECT cursor, event_id, timestamp, event_type, severity,
                           source_id, account_id, trace_id, payload_json
                    FROM events
                    WHERE cursor > ? AND account_id IS NULL
                    ORDER BY cursor ASC LIMIT ?
                    """,
                    (cursor, limit),
                ).fetchall()
        return tuple(
            EventRecord(
                cursor=int(row["cursor"]),
                event_id=row["event_id"],
                timestamp=row["timestamp"],
                event_type=row["event_type"],
                severity=EventSeverity(row["severity"]),
                source_id=row["source_id"],
                account_id=row["account_id"],
                trace_id=row["trace_id"],
                payload=json.loads(row["payload_json"]),
            )
            for row in rows
        )
